"""ga100vfi.console.service — GA100 CMP 170HX fuse surgery console service.

Endpoints:
  GET  /                 tabbed GUI (Fuse Explorer / Glitch & Burn / Drivers / GPU)
  GET  /api/live         fast probe: status + shadow regs. PURE reads, safe any time.
  GET  /api/full         full 488-row dump via CMD_READ + hex window (manual
                         only). 409 {"error": "no GA100 present on this
                         host"} when no GA100 is detected — the configured
                         --bdf is a preference among DETECTED cards, never a
                         ghost address; every BAR0-touching path first
                         verifies sysfs vendor/device (fusedump.require_ga100).
                         Dumps are stored serial-keyed: dumps/sn-<serial>/
                         <stamp>/dump.json (bdf-<bdf> when the serial is
                         unreadable); old layouts stay readable.
  GET  /api/dumps        saved-dump history listing, newest first: [{dir,
                         serial, dumped, driver_bound, verified, row_count,
                         current, foreign, read_state_mismatch, read_stable,
                         read_passes}] over every stored layout; a dir whose
                         dump.json can't be read or parsed lists as
                         {dir, unreadable} instead of failing the listing.
                         read_state_mismatch (task 223): dump's chip witness
                         differs from the live card but the serial matches —
                         this card in a different fuse/read state, own
                         history with a caveat, never foreign. read_stable/
                         read_passes echo the capture's certification
                         (certify_sweep); absent on legacy dumps.
  GET  /api/dumps/get?dir=<rel>  one dump.json by dumps_dir-relative path;
                         404 unless the path resolves inside the dumps
                         store (no ../ escape, no absolute path).
  GET  /api/stock        the PRESENT card's stock baseline: {serial, stock,
                         provenance, is_current}; stock null + reason when
                         no card, serial unreadable, or no baseline yet.
                         The baseline is dumps/sn-<serial>/stock.json —
                         the FIRST dump saved for that serial, never
                         overwritten (see seed_stock_baseline).
  GET  /api/glitch/status  campaign stats + log tail
  POST /api/glitch/start   {params..., mode, records[], token, no_revert, ack_uncertain}  (token needed to burn; no_revert defaults TRUE — a Goldilocks result keeps the glitch window open; ack_uncertain proceeds despite an unresolved burn journal). CiMP shot-rule params (all default ON/sane): require_shot_receipt (refuse shots whose reply lacks pwd=1 e1=0xc2fa — a write-locked VRM ACKs and DROPS dip writes), skip_first_shot (first scored shot of a boot is logged, never fed to the planner — it reads 26-40 mV shallower), max_shots_per_boot=450 / max_lost_per_boot=150 (per-boot ledger shot-ledger.json keyed by boot_id; community finding: nothing hits past ~500 shots on one boot — campaign ends with result "boot-budget", cold-boot to resume). Stats gain no_dip, sentinel, controller_off, budget_stop; reply rail < 100 mV ends the campaign as CONTROLLER OFF (power cycle required).
  POST /api/glitch/stop
  POST /api/revert         {port?} — hand PMBus control back (undo a held window)
  GET  /api/burn/check?row=&value=&mirror=   guards + current row value (dry)
  POST /api/burn/preview   {row, value, mirror} — READ-ONLY preview (no
                           window/arm/token; works on a cold card and in
                           mock): before/delta/after, FF decode, last-wins
                           collision scan, partial-landing hazards
  GET  /api/burn/last      last stored preview + burn report (state dir)
  GET  /api/burn/history   verified burns from the fsync'd journal —
                           {events:[{row,word,ts,serial}]}, the queue's
                           prune source of record across reloads/reboots
  POST /api/burn           {row, value, old, mirror, confirm, token, ack_uncertain}
  POST /api/arm            {phrase: "BURN", bdf?} -> 120s arm token; gated on the target GPU's Goldilocks state (4-check pure-read) — not Goldilocks -> error naming the failing checks, no token
  POST /api/burn/queue_start {records[], <same params as /api/glitch/start>} — ONE request: runs the arm gate (Goldilocks + identity vs newest dump), mints the token, then starts the burn-mode campaign with those records + token. Refuses an empty queue. Returns {started, records, token_ttl, token} or a precise error — the arm->start TTL race cannot happen here.
  GET  /api/driver         driver/modules/blacklist state
  POST /api/driver/op      {op: blacklist|unblacklist|load|unload, confirm}
  GET  /api/vbios/list     roms in rom_dir + saved backups + driver + nvflash info
  GET  /api/vbios/browse?dir=  file-picker listing: subdirs + *.rom (size+md5)
  POST /api/vbios/backup   nvflash --save -> {ok, path, md5} or precise error
  POST /api/vbios/flash    {rom, confirm:true, protectoff} — backup-if-not-fresh
                           (<24h for this serial), optional --protectoff, then
                           nvflash -4 -5 <rom>; refuses while a campaign runs
                           or ANY nvidia kernel MODULE is loaded (nvflash
                           requires nvidia/nvidia_uvm/nvidia_modeset/
                           nvidia_drm UNLOADED — device-unbound alone is not
                           enough — owner, 2026-11-27)
  GET  /api/inforom/list   *.ifr in rom_dir + InfoROM backups + card ids + driver
  GET  /api/inforom/browse file-picker listing: subdirs + *.ifr (size+md5)
  POST /api/inforom/ecc_reset clear the ECC error counters (driver first, else a
                           backed-up InfoROM write; dry_run/confirm)
  POST /api/inforom/backup nvflash --saveinfo -> {ok, path, md5} or precise error
  POST /api/inforom/flash  {file, confirm:true, patch_ids} — device-id gate,
                           backup first, --flashinforom, byte-identical readback
  GET  /api/gpus         all GA100s + live Goldilocks state (skips BAR0 state while nvidia is bound)
  GET  /api/gpus/all     every GPU on the host (nvidia-smi + GA100 PCI scan), driver per BDF
  GET  /api/gpu            nvidia-smi + lspci link state (?bdf= any GPU on the host)
  GET  /api/bound_dump/preflight  driver-bound capture: read-only condition
                           check -> {conditions[], all_ok}; 503 if BAR0 unopenable
  POST /api/bound_dump     guarded capture with the driver BOUND (manual,
                           consented): saves dump.json + driver_bound marker,
                           returns tpc interpretation with verified=false;
                           409 + conditions when preflight refuses
  GET  /api/support_bundle tar.gz: console logs + newest dumps + live snapshot
                           + lspci/dmesg + nvidia-smi snapshot +
                           interpretation trace + the shared report facts
                           (journal, inventory, layout, version, update,
                           actions, hbm, pico — each wrapped: a failing
                           source is a manifest missing[] entry, never a
                           failed bundle) (pure reads; built fully in
                           memory, never a partial download)
  GET  /api/full_report   JSON manifest {files:[{name,present,bytes,error}]}
                           for the save-forever unlock report (?bdf=);
  GET  /api/full_report/zip  the report as zip bytes (report.md +
                           report.json + per-serial dump copies +
                           burn-log + console.log tail + manifest.json),
                           name unlock-report-<utc>.zip — serial-free;
                           built fully in memory, never a partial file
  POST /api/ff/combined   the combined burn list for {features:[..]} —
                           the plan payload's `combined` section alone
                           (same snapshot, same make_plan: single source)
  GET  /api/ff/combined.md ?features=a,b — the same list as markdown
                           bytes (attachment; refusal = JSON error,
                           never a partial file)

Safety model:
  * /api/live never writes to the card.
  * /api/full only issues fuse CMD_READs (FUSEWDATA never written).
  * BAR auto-enable: before mapping BAR0 of a require_ga100-validated
    device the console sets PCI COMMAND memory-enable (bit 1) if the
    kernel left it clear at cold boot (no driver bound -> BAR0 reads
    return garbage). Config-space write only, only behind require_ga100,
    idempotent, one log line per write; failures keep the honest
    "BAR0 unreadable" error path.
  * Burns require: armed token (typed phrase, 120s TTL), current row value
    matching the expected old value, pure 0->1 bit transition, and the burn
    WINDOW (DSOV=0, CRC=0x55, loader 0x120060=0, PLMs open, DEBUGCTRL=0,
    SWIFF=0, IFF_CTRL=0, FUSECTRL idle — mirrors ga100_burn.check_window).
    The write path is then OPENED at burn time by the arm sequence
    (SENSE_CTRL restores EFP, WDATA_SECURE=0 opens FUSEWDATA_PLM — mirrors
    ga100_burn.arm); EFP/WDATA_PLM reading 0 statically does NOT block a
    burn. Standalone burns outside a window are structurally refused.
    Each programmed row then mirrors ga100_burn.program: driver-unbound,
    journal (fsync'd command_may_be_issued before EN=1 can latch), GPIO19
    preflight, EN_SW_OVERRIDE=1 raise, GPIO(0xD65C)/TRIGGER(0xD604) strobe
    bracket around ADDR/WDATA(delta)/CMD_WRITE, restore in finally.
  * The glitch campaign can burn records IN-PROCESS on the first Goldilocks
    (the PCIe window dies seconds after the campaign loop returns, so a
    separate burn call would miss it). Campaign/burn logic mirrors
    cli.py's campaign + the proven glitch_and_burn.py flow.

Run:  sudo python3 -m ga100vfi.console --bdf 0000:41:00.0 --port 8790
      (or the ga100vfi-console script after `pip install -e host/`)
"""
from __future__ import annotations

import argparse
import base64
import glob
import hashlib
import io
import codecs
import contextlib
import functools
import select
import json
import mmap
import os
import re
import shutil
import signal
import socket
import struct
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import uuid
import zipfile
from dataclasses import asdict
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from .. import barwindow
from .. import fusedump as fd
from .. import benchmark, memunlock, overclock, stress, support, syslog
from .. import guarded as gd
from ..bar0 import Bar0, brd_serial, ensure_mem_decode, require_link
from ..version import version_info
from .gui import STUB, build_html, load_dump
from . import hbm_probe
from . import rowinfo

# DNS-rebinding / CSRF guards: the Host must be localhost or an IP literal
# (a rebound domain resolves to this host but keeps its own name in Host),
# and a browser POST's Origin must match the Host. LAN browsing via
# http://<host-ip>:<port> is unaffected.
_IPV4_RE = re.compile(r"^\d{1,3}(\.\d{1,3}){3}$")
# task 226 F5: a real favicon so every console load stops 404ing on
# /favicon.ico (both live and --mock surfaces answer it). A 16x16 32bpp
# ICO — dark tile + green fuse bolt — embedded as base64 so the route
# needs no on-disk asset next to the checkout.
_FAVICON_B64 = (
    "AAABAAEAEBAAAAEAIABoBAAAFgAAACgAAAAQAAAAIAAAAAEAIAAAAAAAQAQAAAAAAAAAAAAA"
    "AAAAAAAAAAAjGhT/IxoU/yMaFP8jGhT/IxoU/yMaFP8jGhT/IxoU/yMaFP8jGhT/IxoU/yMa"
    "FP8jGhT/IxoU/yMaFP8jGhT/IxoU/yMaFP8jGhT/qJiL/6iYi/8jGhT/IxoU/yMaFP8jGhT/"
    "IxoU/yMaFP8jGhT/qJiL/6iYi/8jGhT/IxoU/yMaFP8jGhT/IxoU/yMaFP8jGhT/IxoU/yMa"
    "FP8jGhT/IxoU/1C5P/9QuT//IxoU/yMaFP8jGhT/IxoU/yMaFP8jGhT/IxoU/yMaFP8jGhT/"
    "IxoU/yMaFP8jGhT/IxoU/yMaFP8jGhT/ULk//1C5P/8jGhT/IxoU/yMaFP8jGhT/IxoU/yMa"
    "FP8jGhT/IxoU/yMaFP8jGhT/IxoU/yMaFP8jGhT/ULk//1C5P/9QuT//IxoU/yMaFP8jGhT/"
    "IxoU/yMaFP8jGhT/IxoU/yMaFP8jGhT/IxoU/yMaFP8jGhT/ULk//1C5P/9QuT//IxoU/yMa"
    "FP8jGhT/IxoU/yMaFP8jGhT/IxoU/yMaFP8jGhT/IxoU/yMaFP8jGhT/ULk//1C5P/9QuT//"
    "ULk//yMaFP8jGhT/IxoU/yMaFP8jGhT/IxoU/yMaFP8jGhT/IxoU/yMaFP8jGhT/ULk//1C5"
    "P/9QuT//ULk//yMaFP8jGhT/IxoU/yMaFP8jGhT/IxoU/yMaFP8jGhT/IxoU/yMaFP8jGhT/"
    "ULk//1C5P/9QuT//ULk//yMaFP8jGhT/IxoU/yMaFP8jGhT/IxoU/yMaFP8jGhT/IxoU/yMa"
    "FP8jGhT/ULk//1C5P/9QuT//IxoU/yMaFP8jGhT/IxoU/yMaFP8jGhT/IxoU/yMaFP8jGhT/"
    "IxoU/yMaFP8jGhT/IxoU/yMaFP9QuT//ULk//1C5P/8jGhT/IxoU/yMaFP8jGhT/IxoU/yMa"
    "FP8jGhT/IxoU/yMaFP8jGhT/IxoU/yMaFP8jGhT/IxoU/1C5P/9QuT//IxoU/yMaFP8jGhT/"
    "IxoU/yMaFP8jGhT/IxoU/yMaFP8jGhT/IxoU/yMaFP8jGhT/IxoU/yMaFP8jGhT/ULk//1C5"
    "P/8jGhT/IxoU/yMaFP8jGhT/IxoU/yMaFP8jGhT/IxoU/yMaFP8jGhT/IxoU/yMaFP8jGhT/"
    "IxoU/yMaFP9QuT//ULk//yMaFP8jGhT/IxoU/yMaFP8jGhT/IxoU/yMaFP8jGhT/IxoU/yMa"
    "FP8jGhT/IxoU/yMaFP8jGhT/IxoU/1C5P/8jGhT/IxoU/yMaFP8jGhT/IxoU/yMaFP8jGhT/"
    "IxoU/yMaFP8jGhT/IxoU/yMaFP8jGhT/IxoU/yMaFP8jGhT/IxoU/yMaFP8jGhT/IxoU/yMa"
    "FP8jGhT/AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAA=="
)
_FAVICON = base64.b64decode(_FAVICON_B64)

CFG = {
    "bdf": "0000:41:00.0",
    "rows": list(range(0, 488)),
    "state_dir": os.path.expanduser("~/ga100-fuse-view"),
    "html": None,
    "mock": None,
    # vbios flash phase (task 70) — ROM picker default dir + nvflash override
    "rom_dir": "/home/user/nvidia",
    # self-update (owner 2026-11-28): the console's own source on GitHub;
    # deployed boxes carry host/.git_sha as the honest provenance and
    # update by hard-resetting the checkout onto this ref.
    "update_url": "https://github.com/portz3r0/pico-ga100vfi-console.git",
    "update_branch": "main",
    "nvflash_path": None,
    # burn placement policy (see docs/CONSOLE.md — the Nov-16 brick rules)
    # rows the LEGACY global rule reserves after the last boot FF; the
    # combined planner fills them under the hard rules (blank + per-
    # (chain,block) last-wins + below the card's IFF floor) — the buffer
    # is headroom for the display heuristic, never a hardware limit
    # (rev-123 B4).
    "ff_buffer": 4,
    "ff_tail_reserve": 12, # revert/correction space at the end of the FF region
    "ff_sm_reserve": 16,   # rows kept for re-disabling SMs that turn out bad
    # preview validity window (evidence 122 A4): a stored
    # last-preview.json older than this is 'stale' no matter who reads it
    "preview_max_age_s": 86400,
}

STATE: dict = {"ts": None, "status": None, "shadow": None,
              "error": "service starting — no probe yet"}
state_lock = threading.Lock()
card_lock = threading.Lock()

ARM: dict = {"token": None, "expires": 0.0}

# fuse macro registers (mirror fusedump; burn path is the only writer)
FUSECTRL, FUSEADDR, FUSERDATA, FUSEWDATA = 0x820000, 0x820004, 0x820008, 0x82000C
EN_SW_OVERRIDE, DEBUGCTRL, CRC_STATUS, EFP, DSOV = (0x820040, 0x820060, 0x820070,
                                                    0x820078, 0x820084)
FUSEWDATA_PLM, FUSECTRL_PLM, SBFE, PRIV_MASK = (0x8200F4, 0x8200F8, 0x821108,
                                                0x8200FC)
PROGRAM_DIS, WDATA_SECURE = 0x82007C, 0x82048C
SWIFF, IFF_CTRL = 0x820088, 0x820028          # fusedump EXTRA controller-state regs
LOADER_120060 = 0x120060                      # loader must be quiescent (ga100_dump)
CMD_READ, CMD_WRITE, CMD_SENSE = 1, 2, 3

# Allspark-derived readouts (community guide "The Lab"), READ-ONLY live
# payload only — never written, never part of any burn gate. Interpretations
# carry ALLSPARK_TAG: external claims, not measurements on our silicon.
GFW_BOOT, FEAT_READOUT_1 = 0x00118234, 0x00823818
READOUT_REGS = {"GFW_BOOT": GFW_BOOT, "FEAT_READOUT_1": FEAT_READOUT_1}
ALLSPARK_TAG = "[The Lab / allspark, unverified on our silicon]"

# Values that must never be written (the page shows this list). 'enforced'
# marks what never_write_reason refuses, in the plan check and again right
# before a burn.
NEVER_WRITE = [
    {"register": "FEAT_OVR_ROW_REMAP", "offset": "0x823824", "value": "3",
     "effect": "Destroyed two cards.", "enforced": True,
     "source": ALLSPARK_TAG},
    {"register": "FEAT_OVR_QUADRO", "offset": "0x823808", "value": "0xffffffff",
     "effect": "The card stops during startup, at step 0x29. "
               "Only the driver can undo it.", "enforced": True,
     "source": ALLSPARK_TAG},
    {"register": "Fuse rows 0 and 1", "offset": "rows 0-1",
     "value": "all ones",
     "effect": "The card no longer starts. This cannot be undone.",
     "enforced": True,
     "source": ALLSPARK_TAG},
    {"register": "Fuse record area (FF)", "offset": "rows 222-487",
     "value": "bit 5 set",
     "effect": "Bit 5 marks a record as invalid, so the row is wasted.",
     "enforced": True, "source": ALLSPARK_TAG},
]


NEVER_WRITE_REGISTERS = {0x823824: "FEAT_OVR_ROW_REMAP",
                         0x823808: "FEAT_OVR_QUADRO"}


def never_write_reason(row, value, kind="ff"):
    """Why this fuse write is refused on every card, or None. Rows 0 and 1
    hold the card's own control fuses and no feature needs them, so every
    value is refused there, not only all ones. A boot instruction is
    refused when it writes one of NEVER_WRITE_REGISTERS: its first word
    carries the register address in bits 6-31 (low bits 0x3D)."""
    if row in (0, 1):
        return (f"row {row} holds the card's control fuses — a wrong bit "
                "there stops the card from starting for good")
    if kind == "ff" and (value >> 5) & 1:
        return (f"row {row}: bit 5 is set in 0x{value:08X} — the card would "
                "treat it as a boot instruction, not a record")
    if kind == "iff" and value & 0x3F == 0x3D:
        name = NEVER_WRITE_REGISTERS.get((value >> 4) & ~3)
        if name:
            return (f"row {row}: this boot instruction writes {name}, which "
                    "has destroyed or stopped cards")
    return None


def gfw_boot_note(v):
    """Allspark interpretation of the GFW boot status word."""
    if v == 0x3FF:
        return "clean POST " + ALLSPARK_TAG
    if v == 0x1:
        return ("FWSEC failed-secure-boot-step marker — NOT proof of a "
                "brick; diagnose via FB trained + BAR0 responsive "
                + ALLSPARK_TAG)
    return "boot in progress / other " + ALLSPARK_TAG


def feat_readout_note(v):
    """Allspark interpretation of FEAT_READOUT_1."""
    if v == 0x00000000:
        return "compute unlocked " + ALLSPARK_TAG
    if v == 0x016DB6ED:
        return "throttled " + ALLSPARK_TAG
    return "unknown " + ALLSPARK_TAG


def enrich_readouts(snap, mock=False):
    """Attach Allspark readout interpretations + the never-write list to a
    live/mock snapshot dict. Pure over the dict — never touches the card.
    Mock snapshots missing the keys get plausible synthetic values so the
    frontend always has something to render."""
    st = snap.get("status")
    if isinstance(st, dict):
        gfw, feat = st.get("GFW_BOOT"), st.get("FEAT_READOUT_1")
        if mock:
            if not isinstance(gfw, int):
                gfw = st["GFW_BOOT"] = 0x3FF
            if not isinstance(feat, int):
                feat = st["FEAT_READOUT_1"] = 0x016DB6ED
        if isinstance(gfw, int) and isinstance(feat, int):
            snap["readouts"] = {
                "GFW_BOOT": {"value": gfw, "note": gfw_boot_note(gfw)},
                "FEAT_READOUT_1": {"value": feat,
                                   "note": feat_readout_note(feat)},
                "source": ALLSPARK_TAG}
    snap["never_write"] = NEVER_WRITE
    return snap

# GPIO19 program strobe (ga100_burn: GPIO=0xD65C, TRIGGER=0xD604). Written
# ONLY inside the burn_execute write bracket — never by probe/poller/check.
GPIO_REG, GPIO_TRIGGER = 0xD65C, 0xD604
GPIO_MASK = 0x30FF          # mux[7:0] | out[12] | output-enable[13]

# opened by arm_window at burn time (SENSE_CTRL restores EFP; WDATA_SECURE=0
# opens FUSEWDATA_PLM). A static read of these must NOT block a burn check
# while the window itself is open — ga100_burn.arm() opens them on demand.
ARM_PENDING = (("EFP", EFP, 1),
               ("PROGRAM_DIS", PROGRAM_DIS, 0),
               ("SBFE", SBFE, 0),
               ("WDATA_SECURE", WDATA_SECURE, 0),
               ("FUSEWDATA_PLM", FUSEWDATA_PLM, 0xFFFFFFFF))

# FF record region (chain/block/value records; last record per block wins)
FF_START, FF_END = 222, 487
# FF DECODER WINDOW (rev-100: decoder consumes 222-302 only; burns
# outside are ignored. rev-105-107: IFF_RECORD.start = 303 — rows
# 303-507 execute as IFF boot-stream INSTRUCTIONS; writing an FF record
# there ARMS an instruction (the 2026-11-28 18:49 DEVID burn at rows
# 313/314 did exactly that and the card …075 stopped enumerating).
# The boundary is CARD-DERIVED, not a constant: the first burned row
# with bit5 set is the IFF terminator (the …075 canary at 303 moved the
# boundary from the stock 488 to 303). ff_layout_from_occupied computes
# ff_dec_end from the card's own rows; FF_DEC_END is only the fallback
# for layouts built without values (legacy callers/tests).
FF_DEC_END = 302

MODULES = ["nvidia_drm", "nvidia_modeset", "nvidia_uvm", "nvidia"]
BLACKLIST_FILE = "/etc/modprobe.d/ga100-fuse-blacklist.conf"

# board serials read once per BDF (InfoROM BRD object via the BAR0 PROM shadow)
SERIAL_CACHE: dict = {}


def sh(argv, timeout=15):
    """Run a command with an argv list (no shell, no interpolation) and
    return combined output — stderr merged so error text reaches callers."""
    try:
        p = subprocess.run(argv, shell=False, capture_output=True, text=True,
                           timeout=timeout)
        return (p.stdout + p.stderr).strip()
    except Exception as e:
        return f"<<{argv}: {e}>>"


def driver_of(bdf):
    try:
        return os.path.basename(os.readlink(f"/sys/bus/pci/devices/{bdf}/driver"))
    except OSError:
        return None


NO_GA100 = "no GA100 present on this host"


def resolve_target(requested=None):
    """BDF for every BAR0-touching call. A requested BDF must be GA100
    silicon in sysfs; otherwise the effective card among the DETECTED
    ones. CFG["bdf"] is only a preference among detected cards (see
    effective_bdf) — never a ghost address: after a card swap or a boot
    without the GPU, the pinned BDF can be another vendor's function, and
    fuse CMD_READs there rebooted the host (owner, 2026-11-23). Returns
    (bdf, error); error is None on success."""
    if CFG["mock"]:
        return CFG["bdf"], None
    bdf = requested or effective_bdf(fd.find_ga100s())
    if bdf is None:
        return None, NO_GA100
    try:
        fd.require_ga100(bdf)
    except ValueError as e:
        return None, str(e)
    return bdf, None


def smi_serial(bdf):
    """Board serial of a driver-bound GPU via nvidia-smi, or None."""
    nvml_id = "00000000:" + bdf.split(":", 1)[1] if bdf.count(":") == 2 else bdf
    out = sh(["nvidia-smi", "--id=" + nvml_id, "--query-gpu=serial",
              "--format=csv,noheader"], timeout=10) or ""
    first = out.splitlines()[0].strip() if out else ""
    return first if first.isdigit() else None


def card_serial(bdf):
    """(serial, source) for dump identity. Driver bound -> nvidia-smi;
    unbound -> InfoROM BRD object through BAR0 (cached per BDF); unreadable
    -> (None, "unavailable"). Mock: the mock json's "serial" key."""
    if CFG["mock"]:
        try:
            with open(CFG["mock"]) as f:
                s = json.load(f).get("serial")
            return (str(s), "mock") if s else (None, "unavailable")
        except Exception:
            return None, "unavailable"
    drv = driver_of(bdf)
    if drv and "nvidia" in drv:
        s = smi_serial(bdf)
        return (s, "nvidia-smi") if s else (None, "unavailable")
    hit = SERIAL_CACHE.get(bdf)
    if hit:
        return (hit, "inforom")
    try:
        ensure_bar0_decode(bdf)   # cold boot: decode off -> PROM reads garbage
        with Bar0(bdf) as bar:
            s = brd_serial(bar.mm)
    except OSError:
        s = None
    # cache only successes: a failed read (cold boot, decode off, flaky
    # PROM) must not pin the card "unavailable" for the process lifetime —
    # the burn identity gate needs a real retry, not a cached negative.
    if s:
        SERIAL_CACHE[bdf] = s
    return (s, "inforom") if s else (None, "unavailable")


def dump_out_dir(serial, bdf, stamp):
    """Dump storage is keyed by CARD, not by slot: dumps/sn-<serial>/<stamp>.
    A card that moves slots keeps its history; a slot that gets a new card
    does not inherit the old card's dumps. bdf-<bdf> when the serial could
    not be read. Old layouts (dumps/<stamp>, dumps/<bdf>/<stamp>) stay
    readable — _bundle_dump_dirs walks the whole tree."""
    card = f"sn-{serial}" if serial else f"bdf-{bdf}"
    return os.path.join(dumps_dir(), card, stamp)


_DUMP_SERIAL_CACHE: dict = {}


def dump_serial_of(dd):
    """Serial recorded in a dump dir's dump.json, or None (old dump or
    unreadable). Cached by (dir, mtime) — /api/live polls this path."""
    path = os.path.join(dd, "dump.json")
    try:
        mtime = os.path.getmtime(path)
    except OSError:
        return None
    hit = _DUMP_SERIAL_CACHE.get(dd)
    if hit and hit[0] == mtime:
        return hit[1]
    serial = None
    try:
        with open(path) as f:
            serial = json.load(f).get("serial")
    except (OSError, ValueError):
        serial = None
    _DUMP_SERIAL_CACHE[dd] = (mtime, serial)
    return serial


# --------------------------------------------------------------- die-ID gate
# Fuse rows 8-15: factory-programmed die identity. No burn path ever writes
# them (FPF burns live at 2/3/6/7/48/49, FF/IFF at 128+), they exist on stock
# cards, and they are readable via CMD_READ outside any Goldilocks window
# (CMD_READ is gated by FUSECTRL_PLM, not EFP) — the same fuse macro the burn
# itself uses. The board serial is the fleet's operational key but lives in
# the WRITABLE InfoROM and its read can fail (dumps then key by BDF); rows
# 8-15 are the substrate-bound witness that catches a re-flashed label, a
# swapped die, or a dump filed under the wrong serial. Row NUMBERS are
# reported, never values — the die ID is card-identifying.
DIE_ID_ROWS = tuple(range(8, 16))

# Full chip-identity witness (evidence 122 A1 §1): rows 8-15 (die ID) plus
# the per-die config rows 55-86. No burn path writes them either. The rows
# 55-86 group STRENGTHENS the key; rows 8-15 remain the minimum without
# which no key is computed (old dumps and old cards carry them).
CHIP_ID_ROWS = tuple(range(8, 16)) + tuple(range(55, 87))


def _parse_row_word(v):
    """Row value -> int, accepting ints and int-strings (base 0), else None."""
    if isinstance(v, str):
        try:
            return int(v, 0)
        except ValueError:
            return None
    return v if isinstance(v, int) else None


def chip_key(rows):
    """16-hex-digit chip identity key (evidence 122 A1): sha256 over
    '\\n'.join(f'{r}={rows[r]:08X}' for r in CHIP_ID_ROWS if r in rows),
    None unless ALL of rows 8-15 are present — a partial witness keys
    nothing. Rows dict accepts int or str keys, int or int-string values
    (the same surface dump.json and the mock feed carry).

    This is the PRIMARY card key: the unwritable substrate witness that
    survives an InfoROM serial rewrite and a card swap in the same slot.
    It is stamped on every journal event, stored in every dump, carried in
    every preview and report record; artifacts without it are
    'unattributed' and NEVER merged into a chip-attributed history.
    The key is one-way: stored artifacts never disclose the ID values."""
    if not rows:
        return None
    got = {}
    for r in CHIP_ID_ROWS:
        for k in (r, str(r)):
            if k in rows:
                v = _parse_row_word(rows[k])
                if v is not None:
                    got[r] = v & 0xFFFFFFFF
                break
    if any(r not in got for r in range(8, 16)):
        return None
    body = "\n".join(f"{r}={got[r]:08X}" for r in CHIP_ID_ROWS if r in got)
    return hashlib.sha256(body.encode()).hexdigest()[:16]


def _chip_key_via_macro(rd, wr):
    """chip_key over the live ID rows read through an OPEN fuse macro, with
    the EN discipline read_die_id uses: EN_SW_OVERRIDE cleared for the reads
    (the shadow plane answers CMD_READ with stable garbage while it is set)
    and restored after. Errors answer None — an unreadable witness must
    never fake an identity."""
    try:
        en_saved = rd(EN_SW_OVERRIDE)
        if en_saved != 0:
            wr(EN_SW_OVERRIDE, 0)
            time.sleep(0.05)
        try:
            return chip_key({r: read_row_via(rd, wr, r)
                             for r in CHIP_ID_ROWS})
        finally:
            if en_saved != 0:
                wr(EN_SW_OVERRIDE, en_saved)
                time.sleep(0.05)
    except Exception:
        return None


# Live chip witness (task-129 owner-scope rule): every information
# surface must be able to name the CURRENTLY SELECTED chip, not the slot.
# The key comes from the 124 chip_key helper through the die-ID read; a
# TTL cache keeps the 1 s poll trio cheap while a swap is caught within
# LIVE_CHIP_TTL_S — and a CHANGED key invalidates the bdf-keyed serial
# cache so the previous occupant's serial can never impersonate the new
# card in the status rail (inventory 130 row 1, doctrine item 3).
LIVE_CHIP_TTL_S = 10.0
LIVE_CHIP: dict = {}                       # bdf -> {"chip","source","t"}
_live_chip_lock = threading.Lock()


def live_chip(bdf, force=False):
    """(chip, source) best-effort for the card present at bdf RIGHT NOW
    (TTL-cached; mock reads the mock json's own rows — no card lock).
    A failed read returns (None, reason) and never pins a stale key:
    on failure the cached key is kept ONLY while young, dropped when it
    ages past 4 TTLs (card gone). Side effect on KEY CHANGE: the serial
    cache for the slot is dropped (card-swap invalidation)."""
    now = time.time()
    with _live_chip_lock:
        hit = LIVE_CHIP.get(bdf)
    if hit and not force and now - hit["t"] < LIVE_CHIP_TTL_S:
        return hit["chip"], hit["source"]
    rows, err = read_die_id(bdf)
    ck = chip_key(rows) if rows else None
    src = "live chip-ID read (fuse rows 8-15,55-86)" if ck \
        else f"not captured — {err or 'no chip-ID witness'}"
    if ck is None and hit and now - hit["t"] < 4 * LIVE_CHIP_TTL_S:
        return hit["chip"], hit["source"]       # transient read failure
    if hit and hit["chip"] != ck:
        # card swap witnessed: nothing keyed by the old card survives
        SERIAL_CACHE.pop(bdf, None)
        with state_lock:
            if STATE.get("serial") and hit["serial"] is not None \
                    and STATE.get("serial") == hit["serial"]:
                STATE["serial"] = None
                STATE["serial_source"] = "dropped — chip key changed"
    with _live_chip_lock:
        LIVE_CHIP[bdf] = {"chip": ck, "source": src, "t": now,
                          "serial": (STATE.get("serial")
                                     if STATE else None)}
    return ck, src


def read_die_id(bdf):
    """Live fuse rows 8-15 via CMD_READ, two passes, stability required
    (an unstable witness guards nothing). EN_SW_OVERRIDE is cleared for the
    reads and restored — with it set the shadow plane answers CMD_READ with
    stable garbage. Returns (rows, None) or (None, error)."""
    if CFG["mock"]:
        try:
            with open(CFG["mock"]) as f:
                rows = json.load(f).get("rows", {})
            got = {}
            for r in CHIP_ID_ROWS:
                v = rows.get(str(r))
                if isinstance(v, str):
                    v = int(v, 0)
                if isinstance(v, int):
                    got[r] = v
            return (got, None) if got else (None, "mock dump has no chip-ID rows")
        except Exception as ex:
            return None, f"mock rows unreadable: {ex}"
    ensure_bar0_decode(bdf)
    if not card_lock.acquire(timeout=5.0):
        return None, "card busy (campaign or dump in progress)"
    try:
        bar = fd.Bar(bdf)
        passes = []
        try:
            rd, wr = bar.rd, bar.wr
            en_sw = rd(EN_SW_OVERRIDE)
            if en_sw != 0:
                wr(EN_SW_OVERRIDE, 0)
                time.sleep(0.05)
            saved_addr = rd(FUSEADDR)
            try:
                for _ in range(2):
                    passes.append({r: read_row_via(rd, wr, r)
                                   for r in CHIP_ID_ROWS})
            finally:
                wr(FUSEADDR, saved_addr)
                if en_sw != 0:
                    wr(EN_SW_OVERRIDE, en_sw)
                    time.sleep(0.05)
        finally:
            bar.close()
    except (OSError, RuntimeError) as ex:
        return None, f"die-ID read failed: {ex}"
    finally:
        card_lock.release()
    if passes[0] != passes[1]:
        diff = [r for r in CHIP_ID_ROWS if passes[0][r] != passes[1][r]]
        return None, ("die-ID read unstable across two passes (rows "
                      + ",".join(map(str, diff)) + ") — untrusted witness")
    return passes[0], None


def _dump_die_rows(path):
    """chip-ID rows (8-15 + 55-86, whatever the dump carries) from a saved
    dump.json/stock.json, or None if none are present."""
    try:
        with open(path) as f:
            rows = json.load(f).get("rows") or {}
    except (OSError, ValueError):
        return None
    out = {}
    for r in CHIP_ID_ROWS:
        v = rows.get(str(r))
        if isinstance(v, str):
            try:
                v = int(v, 0)
            except ValueError:
                v = None
        if isinstance(v, int):
            out[r] = v
    return out or None


def _serial_dump_candidates(serial):
    """dump.json/stock.json files under dumps/sn-<serial>/, newest first."""
    base = os.path.join(dumps_dir(), f"sn-{serial}")
    found = []
    for root, _dirs, files in os.walk(base):
        for fn in files:
            if fn in ("dump.json", "stock.json"):
                p = os.path.join(root, fn)
                try:
                    found.append((os.path.getmtime(p), p))
                except OSError:
                    continue
    found.sort(reverse=True)
    return [p for _m, p in found]


def die_id_gate(bdf, dump_rel=None):
    """Burn identity gate: serial required, live die-ID (rows 8-15) must
    match the dump the burn is sourced from.

    dump_rel: dumps_dir-relative dump the payload was sourced from (the GUI
    sends the shown dump's dir); empty -> the newest saved dump for this
    serial that carries rows 8-15. No comparable dump -> pass with a note
    (first burn for this serial: nothing to compare yet). A dump explicitly
    selected but WITHOUT rows 8-15 fails — the operator chose it as the
    payload source, so its substrate must be verifiable.

    Returns {ok, serial, serial_source, checked_against, rows_differ, note?}
    or {ok: False, error} — errors name row numbers, never values."""
    if CFG["mock"]:
        # mock bench: no physical card, no InfoROM, no fuse macro — the
        # substrate witness is vacuously satisfied, like the other
        # hardware-bound guards
        return {"ok": True, "mock": True, "serial": None,
                "serial_source": "mock", "checked_against": None,
                "rows_differ": [],
                "note": "mock bench — no physical identity to verify"}
    serial, src = card_serial(bdf)
    if not serial:
        return {"ok": False,
                "error": f"serial unreadable on {bdf} — burns require serial "
                         "identity (no BDF fallback)"}
    live, err = read_die_id(bdf)
    if live is None:
        return {"ok": False, "serial": serial, "serial_source": src,
                "error": err}
    ref, ref_label = None, None
    if dump_rel:
        dumps_root = os.path.abspath(dumps_dir())
        p = os.path.normpath(os.path.join(dumps_root, str(dump_rel)))
        if not p.startswith(dumps_root + os.sep):
            return {"ok": False, "serial": serial,
                    "error": f"dump path escapes the dumps dir: {dump_rel}"}
        cand = p if os.path.isfile(p) else os.path.join(p, "dump.json")
        if not os.path.isfile(cand):
            return {"ok": False, "serial": serial,
                    "error": f"selected dump not found: {dump_rel}"}
        ref = _dump_die_rows(cand)
        ref_label = str(dump_rel)
        if ref is None:
            return {"ok": False, "serial": serial, "checked_against": ref_label,
                    "error": f"selected dump {dump_rel} has no rows 8-15 — "
                             "cannot verify the substrate; re-dump the card"}
    else:
        for cand in _serial_dump_candidates(serial):
            ref = _dump_die_rows(cand)
            if ref:
                ref_label = os.path.relpath(cand, dumps_dir())
                break
    if ref is None:
        return {"ok": True, "serial": serial, "serial_source": src,
                "checked_against": None, "rows_differ": [],
                "note": "no saved dump with rows 8-15 for this serial — "
                        "die-ID recorded, nothing to compare yet"}
    differ = [r for r in CHIP_ID_ROWS
              if r in ref and r in live and ref[r] != live[r]]
    if differ:
        return {"ok": False, "serial": serial, "serial_source": src,
                "checked_against": ref_label, "rows_differ": differ,
                "error": "die-ID mismatch vs " + (ref_label or "saved dump")
                         + " at rows "
                         + ",".join(map(str, differ))
                         + " — the card in the slot is not the card that "
                           "dump came from (re-flashed InfoROM, swapped die, "
                           "or wrong dump selected)"}
    out = {"ok": True, "serial": serial, "serial_source": src,
           "checked_against": ref_label, "rows_differ": []}
    missing = [r for r in CHIP_ID_ROWS if r in live and r not in ref]
    if missing:
        out["note"] = ("dump rows " + ",".join(map(str, missing))
                       + " unreadable — partial compare")
    return out


# ---------------------------------------------------------------- probe
def ensure_bar0_decode(bdf):
    """BAR auto-enable before any BAR0 mapping of `bdf`.

    Cold-boot finding (bench-host, 2026-11-23): with no driver bound the kernel
    leaves PCI COMMAND memory-enable clear — BAR0 reads return garbage and
    the console honestly says "BAR0 unreadable". Set the bit, but ONLY for
    require_ga100-validated devices (config-space writes never go near
    another vendor's function). One log line when a write happened.
    Any failure is silent here: the caller's existing honest error path
    (probe's FUSECTRL check, dump_card's read failures) still reports an
    unreadable BAR0."""
    try:
        fd.require_ga100(bdf)
        if ensure_mem_decode(bdf):
            sys.stdout.write(f"{datetime.now().strftime('%H:%M:%S')} "
                             f"BAR auto-enable: set PCI COMMAND "
                             f"memory-enable on {bdf}\n")
            sys.stdout.flush()
    except (ValueError, OSError):
        pass


def probe(bdf):
    """Pure-read probe: status + shadow + TPC registers. Zero register
    writes to the card; the only host-side write is ensure_bar0_decode's
    PCI COMMAND memory-enable for this require_ga100-validated device."""
    ensure_bar0_decode(bdf)
    path = f"/sys/bus/pci/devices/{bdf}/resource0"
    barwindow.check_open()
    require_link(bdf)
    f = os.open(path, os.O_RDONLY | os.O_SYNC | os.O_CLOEXEC)   # OS-enforced
    try:                                                         # read-only
        mm = mmap.mmap(f, fd.MAP_SIZE, mmap.MAP_SHARED, mmap.PROT_READ)
        try:
            def rd(o):
                return struct.unpack_from("<I", mm, o)[0]
            if rd(FUSECTRL) == 0xFFFFFFFF:
                return {"error": "BAR0 unreadable — bus hung or PCIe link down "
                                 "(normal mid-glitch / after reset)"}
            status = {k: rd(o) for k, o in fd.STATUS_REGS.items()}
            for k, o in READOUT_REGS.items():   # Allspark readouts, pure reads
                status[k] = rd(o)
            shadow = {k: rd(o) for k, o in fd.SHADOW_REGS.items()}
            for i in range(8):
                shadow[f"TPC_DEFECTIVE_GPC{i}"] = rd(fd.TPC_DEFECT_FF[i])
                shadow[f"TPC_FFDISABLE_GPC{i}"] = rd(fd.TPC_FFDIS_BASE + 4 * i)
                shadow[f"TPC_DISABLE_GPC{i}"] = rd(fd.TPC_DISABLE_BASE + 4 * i)
                shadow[f"CTRL_TPC_GPC{i}"] = rd(fd.CTRL_TPC_BASE + 4 * i)
            window_ok, window_checks = burn_window(rd)   # read-only verdict
            if bdf in SERIAL_CACHE:
                serial = SERIAL_CACHE[bdf]
            else:
                serial = brd_serial(mm)   # PROM shadow read; cached per BDF
                SERIAL_CACHE[bdf] = serial
            return enrich_readouts(
                {"status": status, "shadow": shadow,
                 "window_ok": window_ok, "window_checks": window_checks,
                 "serial": serial, "serial_source": "inforom",
                 "tpc": fd.tpc_summary(shadow),
                 "driver": driver_of(bdf),
                 "bdf": bdf,
                 "ts": datetime.now().isoformat(timespec="seconds")})
        finally:
            mm.close()
    finally:
        os.close(f)


def poller(interval):
    while True:
        if not card_lock.acquire(timeout=0.5):
            time.sleep(interval)
            continue
        try:
            if CFG["mock"]:
                try:
                    with open(CFG["mock"]) as f:
                        snap = json.load(f)
                    snap["ts"] = datetime.now().isoformat(timespec="seconds")
                    enrich_readouts(snap, mock=True)
                except Exception as e:        # a bad mock path must not kill
                    snap = {"error": f"mock failed: {e}"}  # the poll thread
            else:
                # follow the card that is actually present — the unit file
                # may pin a --bdf from before the card moved slots
                bdf = effective_bdf(fd.find_ga100s())
                try:
                    if bdf is None:
                        snap = {"error": NO_GA100,
                                "ts": datetime.now().isoformat(
                                    timespec="seconds")}
                    else:
                        drv = driver_of(bdf)
                        if drv and "nvidia" in drv:
                            # Raw BAR0 reads against a GSP-driven card can wedge
                            # the GSP (WPR2 stuck -> cold-boot-only recovery).
                            # Never probe while the nvidia driver is bound.
                            snap = {"paused": f"driver '{drv}' bound — raw BAR0 "
                                            f"live view disabled (Drivers tab -> "
                                            f"Unload nvidia stack to resume)",
                                   "driver": drv, "bdf": bdf,
                                   "ts": datetime.now().isoformat(timespec="seconds")}
                            enrich_paused(snap)
                        else:
                            snap = probe(bdf)
                except Exception as e:
                    snap = {"error": f"probe failed: {e}"}
                note = default_note(bdf)
                if note:
                    snap["default_note"] = note
        finally:
            card_lock.release()
        # task-129 owner-scope rule (inventory 130 row 1): the live
        # header's identity is the CHIP of the card present, not the
        # slot. Read outside the lock above (read_die_id takes its own).
        try:
            cb = CFG["bdf"] if CFG["mock"] else (snap.get("bdf")
                                                 or effective_bdf(
                                                     fd.find_ga100s()))
            if cb:
                ck, csrc = live_chip(cb)
                _li: dict = {"chip": ck, "chip_source": csrc}
                snap.update(_li)
        except Exception:
            _none: dict = {"chip": None}
            snap.update(_none)
        with state_lock:
            STATE.clear()
            STATE.update(snap)
        time.sleep(interval)


# ---------------------------------------------------------------- full dump
def parse_hexwindow(hw):
    hexnon = []
    if os.path.exists(hw):
        for ln in open(hw):
            m = re.match(r"0x([0-9A-Fa-f]+)\s+0x([0-9A-Fa-f]+)", ln)
            if m and int(m.group(2), 16):
                hexnon.append([int(m.group(1), 16), int(m.group(2), 16)])
    return hexnon


def dumps_dir():
    return os.path.join(CFG["state_dir"], "dumps")


# ------------------------------------------------- driver-bound guarded dump
PAUSED_HINT = ("live view paused: the nvidia driver is bound and raw BAR0 "
               "reads can wedge GSP. Fuse values only change via burns or "
               "glitches — if anything changed since the last dump, take a "
               "manual fuse dump. A manual guarded capture is available "
               "(button below); its results are UNVERIFIED while the "
               "driver is loaded.")


def last_dump_age_s(serial=None):
    """Age in seconds of the newest complete dump (a dir holding a
    dump.json), or None when the state dir has none. With `serial`,
    only dumps recorded under that card serial count — after a card
    swap the OLD card's dumps must not vouch for the NEW card."""
    dirs = _bundle_dump_dirs()
    if serial is not None:
        dirs = [dd for dd in dirs if dump_serial_of(dd) == serial]
    if not dirs:
        return None
    try:
        return round(time.time() - os.path.getmtime(
            os.path.join(dirs[-1], "dump.json")), 1)
    except OSError:
        return None


def enrich_paused(snap, bdf=None):
    """A paused /api/live snapshot must explain itself and point at the
    manual guarded capture (the pause is not a dead end). The last-dump
    age refers to SAME-SERIAL dumps only."""
    if snap.get("paused"):
        snap["manual_dump_available"] = True
        snap["paused_hint"] = PAUSED_HINT
        bdf = bdf or snap.get("bdf")
        serial, src = card_serial(bdf) if bdf else (None, "unavailable")
        snap["serial"] = serial
        snap["serial_source"] = src
        age = last_dump_age_s(serial)
        snap["last_dump_age_s"] = age
        if age is None:
            snap["last_dump_note"] = (
                f"no dump yet for this card (serial {serial})" if serial
                else "no dump yet for this card (serial unavailable)")
    return snap


def bound_dump_preflight():
    """GET /api/bound_dump/preflight — read-only condition check.
    Returns (http_code, payload)."""
    if CFG["mock"]:
        return 200, {"mock": True, "all_ok": True, "conditions": [
            {"name": c[0], "ok": True, "value": c[1], "expected": c[2],
             "hint": ""} for c in (
                ("PMC_BOOT_0 is GA100", "0x001700a1", "chip id 0x170"),
                ("FUSECTRL_PLM open (host read access)", "0xffffffff", "0xFFFFFFFF"),
                ("DEBUGCTRL zero", "0x00000000", "0x0"),
                ("SWIFF zero", "0x00000000", "0x0"),
                ("IFF_CTRL zero", "0x00000000", "0x0"),
                ("FUSECTRL idle", "0x00040000", "state 4 (idle)"),
                ("EN_SW_OVERRIDE canonical", "0x00000000", "0x0 or 0x1"),
                ("FUSEADDR canonical", "0x00000000", "< 512"))]}
    bdf, err = resolve_target()
    if bdf is None:
        return 409, {"error": err}
    try:
        with gd.Bar(bdf) as bar:
            conds = gd.preflight(bar)
    except Exception as e:      # BAR0 unopenable (or gd.CaptureError)
        return 503, {"error": f"BAR0 unopenable on {bdf}: {e}"}
    return 200, {"conditions": conds,
                 "all_ok": all(c["ok"] for c in conds)}


def _bound_shadow_regs(regs):
    """Shadow/FF register view of a guarded regs dict, shaped like probe()'s
    shadow so fusedump.tpc_summary runs unchanged over it."""
    shadow = {name: regs.get(off) for name, off in fd.SHADOW_REGS.items()}
    for i in range(8):
        shadow[f"TPC_DEFECTIVE_GPC{i}"] = regs.get(fd.TPC_DEFECT_FF[i])
        shadow[f"TPC_FFDISABLE_GPC{i}"] = regs.get(fd.TPC_FFDIS_BASE + 4 * i)
        shadow[f"TPC_DISABLE_GPC{i}"] = regs.get(fd.TPC_DISABLE_BASE + 4 * i)
        shadow[f"CTRL_TPC_GPC{i}"] = regs.get(fd.CTRL_TPC_BASE + 4 * i)
    return shadow


# ------------------------------------------------------------ HBM capacity
# rev-123 B1: memory ceilings must be COMPUTED from actual stack
# identities — never an assumed per-FBP default. Global CFG1 @ BAR0
# 0x009A0204 is self-describing (nvidia-cmp170hx-unlock-reference):
# strap byte bits[23:16] -> GB per stack (a stack is 2 FBPs), feature
# byte bits[15:8] -> active-stack count. Values outside the VERIFIED
# tables decode to an honest NULL — the old formula multiplied the live
# FBP count by the A100-80GB 8 GB/FBP assumption and shipped 64/80 GB
# on an 8 GB CMP 170HX. The 12-FBP width is the GA100 die (chipid 0x17):
# both call sites already run GA100-verified paths (resolve_target /
# fd.dump_card refuse non-GA100 silicon) — stated here explicitly.
CFG1_GLOBAL = 0x009A0204
_HBM_STRAP_GB = {0x44: 2, 0x54: 2, 0x66: 8, 0x70: 8, 0x77: 16}
_HBM_FEATURE_STACKS = {0x00: 4, 0x90: 5}


def hbm_capacity(fbp_disable, fbp_defective, cfg1=None):
    """(GA100, chipid 0x17) memory ceilings from the card's REAL HBM
    strap (rev-123 B1). cfg1 = the raw 0x9A0204 readout or None.
    Identity unavailable/unknown -> live/max are None with a mem_note;
    this function NEVER falls back to a per-FBP GB default. Defective
    slots are not live memory either (the old live count kept FBP6 —
    the dummy position — on the bench card)."""
    dis = int(fbp_disable or 0)
    dsc = int(fbp_defective or 0)
    live_fbp = 12 - len(fd.bits(dis)) - len(fd.bits(dsc & ~dis))
    max_fbp = 12 - len(fd.bits(dsc))
    strap = (cfg1 >> 16) & 0xFF if isinstance(cfg1, int) else None
    feat = (cfg1 >> 8) & 0xFF if isinstance(cfg1, int) else None
    per_stack = _HBM_STRAP_GB.get(strap)
    if (not isinstance(cfg1, int) or cfg1 == 0
            or (cfg1 & 0xFFFF0000) == 0xBADF0000
            or per_stack is None or feat not in _HBM_FEATURE_STACKS):
        why = ("no CFG1 0x009A0204 readout (identity unavailable)"
               if not isinstance(cfg1, int)
               else "HBM strap unknown (CFG1=0x%08X)" % (cfg1 & 0xFFFFFFFF))
        return {"live_mem_gb": None, "max_mem_gb": None, "per_fbp_gb": None,
                "mem_note": "cannot determine: " + why, "mem_basis": None,
                "live_fbp_count": live_fbp, "max_fbp_count": max_fbp}
    per_fbp = per_stack // 2   # stack = 2 FBP
    return {"live_mem_gb": per_fbp * live_fbp,
            "max_mem_gb": per_fbp * max_fbp,
            "per_fbp_gb": per_fbp,
            "mem_note": None,
            "mem_basis": "CFG1 strap 0x%02X · %d GB/stack" % (strap, per_stack),
            "live_fbp_count": live_fbp, "max_fbp_count": max_fbp}


def cfg1_from_regs(regs):
    """The dump's own CFG1 readout if its regs map carries one (bound
    dumps record BAR0 reads; plain dumps may not). Never invented."""
    if not isinstance(regs, dict):
        return None
    for k, v in regs.items():
        try:
            off = int(k, 0) if isinstance(k, str) else int(k)
        except (TypeError, ValueError):
            continue
        if off != CFG1_GLOBAL:
            continue
        try:
            return (int(v, 0) if isinstance(v, str) else int(v)) & 0xFFFFFFFF
        except (TypeError, ValueError):
            return None
    return None


def read_cfg1(bdf):
    """Pure read of global CFG1 through the same BAR0 readers /api/hbm
    uses (gpcprobe ioctl when the driver is bound, resource0 in surgery
    mode). Returns the word or None on ANY failure — None keeps the
    capacity honest-null; there is no default."""
    try:
        try:
            rd, _src, closer = hbm_probe._reader_gpcprobe(bdf)
        except OSError:
            try:
                rd, _src, closer = hbm_probe._reader_resource0(bdf)
            except OSError:
                return None
        try:
            return rd(CFG1_GLOBAL) & 0xFFFFFFFF
        finally:
            closer()
    except Exception:
        return None


def apply_mem_ceilings(d, cfg1=None):
    """(Re)compute the memory ceilings of a dump dict from its OWN
    shadow + CFG1 identity (rev-123 B1) — this repairs saved dumps
    whose ceilings carry the retired ×8 default before the console ever
    renders them. No FBP word, no identity -> honest NULL, never 64/80."""
    if "ceilings" not in d and "shadow" not in d:
        return
    sh = d.get("shadow") or {}
    c = dict(d.get("ceilings") or {})
    if cfg1 is None:
        cfg1 = cfg1_from_regs(d.get("regs"))
    if (not isinstance(sh.get("FBP_DISABLE"), int)
            and not isinstance(sh.get("FBP_DEFECTIVE"), int)):
        c.update({"live_mem_gb": None, "max_mem_gb": None,
                  "per_fbp_gb": None, "mem_basis": None,
                  "mem_note": "cannot determine: dump carries no FBP "
                              "disable/defective word"})
    else:
        cap = hbm_capacity(sh.get("FBP_DISABLE"), sh.get("FBP_DEFECTIVE"),
                           cfg1)
        c.update({k: cap[k] for k in
                  ("live_mem_gb", "max_mem_gb", "per_fbp_gb", "mem_note",
                   "mem_basis")})
    d["ceilings"] = c


def bound_dump_api():
    """POST /api/bound_dump — guarded capture under card_lock, saved as a
    normal dump.json (interpretation + support bundle pick it up) with a
    driver_bound marker. Returns (http_code, payload); 409 on preflight
    refusal."""
    if CFG["mock"]:
        return 200, {"error": "bound dump needs a live card — run the "
                              "console without --mock"}
    bdf, err = resolve_target()
    if bdf is None:
        return 409, {"error": err}
    if not card_lock.acquire(timeout=1.0):
        return 200, {"error": "card busy (campaign or dump in progress)"}
    try:
        res = gd.guarded_capture(bdf)
        if "error" in res:
            if res.get("conditions"):
                return 409, res
            return 200, res
        regs = {int(k, 16): v for k, v in res["regs"]["after"].items()}
        shadow = _bound_shadow_regs(regs)
        hexnonzero = [[a, v] for a, v in sorted(regs.items())
                      if v and gd.FUSE_BASE <= a < gd.FUSE_BASE + gd.FUSE_SIZE]
        tpc = fd.tpc_summary(shadow, hexnonzero)
        serial, serial_src = card_serial(bdf)   # bound capture -> nvidia-smi
        # rev-123 B1: memory ceilings from the card's REAL HBM strap
        # (pure CFG1 read under the held card_lock); unknown identity ->
        # honest nulls, never the retired A100 ×8 default.
        cap = hbm_capacity(shadow.get("FBP_DISABLE"),
                           shadow.get("FBP_DEFECTIVE"), read_cfg1(bdf))
        d = {"bdf": bdf, "serial": serial, "serial_source": serial_src,
             "started": res["ts"],
             "finished": datetime.now().isoformat(),
             "driver": driver_of(bdf), "driver_bound": True,
             "verified": False,
             "rows": {str(i): v for i, v in enumerate(res["rows"])},
             "row_count": len(res["rows"]),
             "passes_agree": res["passes_agree"],
             "regs": res["regs"],
             "shadow": shadow, "hexnonzero": hexnonzero,
             "ceilings": {
                 "live_gpc": 8 - len(fd.bits(shadow.get("GPC_DISABLE", 0))),
                 "max_gpc": 8 - len(fd.bits(shadow.get("GPC_DEFECTIVE", 0))),
                 "live_fbp": 12 - len(fd.bits(shadow.get("FBP_DISABLE", 0))),
                 "max_fbp": 12 - len(fd.bits(shadow.get("FBP_DEFECTIVE", 0))),
                 "live_mem_gb": cap["live_mem_gb"],
                 "max_mem_gb": cap["max_mem_gb"],
                 "per_fbp_gb": cap["per_fbp_gb"],
                 "mem_note": cap["mem_note"],
                 "mem_basis": cap["mem_basis"],
             },
             "tpc": tpc}
        crc = regs.get(fd.CRC_STATUS)
        if isinstance(crc, int):
            d["crc_ok"] = (crc & 0xFF) == 0x55
        # task 223: the guarded capture already reads two passes and
        # refuses on disagreement (pass_agreement) — that IS its
        # certification; stamp it so the picker sees a certified read.
        d["read_stable"] = bool(res.get("passes_agree"))
        d["read_passes"] = 2
        d["fingerprint"] = fd.fingerprint(shadow, regs.get(fd.SBFE))
        # chip identity (evidence 122 A1 §3): pure read over rows already
        # captured — no extra BAR0 pass
        d["chip"] = chip_key(d.get("rows") or {})
        out = dump_out_dir(serial, bdf,
                           datetime.now().strftime("%Y%m%d-%H%M%S-bound"))
        os.makedirs(out, exist_ok=True)
        with open(os.path.join(out, "dump.json"), "w") as f:
            json.dump(d, f, default=str)
        return 200, {"saved": out, "bdf": bdf, "serial": serial,
                     "ts": res["ts"],
                     "driver_bound": True, "verified": False,
                     "passes_agree": res["passes_agree"],
                     "tpc": tpc, "totals": tpc["totals"],
                     "ceilings": d["ceilings"]}
    finally:
        card_lock.release()


def _hbm_enrich(out):
    """rev-123 B2: per-stack PHYSICAL-PRESENCE evidence on the
    driver-less zero-write surface. What IS determinable with pure reads:
      * a stack whose FBPA apertures answer the unicast CFG1 liveness map
        is PRESENT (responder => silicon);
      * a dark stack's fuses CLASSIFY why it is dark (harvested vs
        defective) — the FBP6/11 dummy-position finding (cmp170hx-ref)
        supports treating dark-DEFECTIVE as absent;
      * a dark-HARVESTED stack's presence is NOT provable read-only (its
        FBPA apertures go dark with the FBP disable; only a write-arm
        sweep could probe it) — the console says exactly that.
    Vendor/device ID stays null with an explicit gap line: the HBM has no
    I2C/SPD sideband; identity lives behind the FB IEEE1500 TAP, whose
    arming needs writes (driver/gpcprobe only)."""
    if not isinstance(out, dict) or out.get("error"):
        return out
    identity_gap = ("vendor/device ID needs the I1500 DEVICE_ID sweep "
                    "(writes; driver/gpcprobe only) — not determinable "
                    "on the driver-less zero-write path")
    for s in out.get("stacks") or []:
        if s.get("live_fbpas"):
            s["presence"] = "responding"
            s["presence_evidence"] = ("FBPA unicast CFG1 responses: "
                                      + ",".join(str(f) for f in
                                                 s["live_fbpas"]))
        elif s.get("state") == "defective":
            s["presence"] = "dark-defective"
            _fbps = s.get("fbp") or []
            if 6 in _fbps or 11 in _fbps:
                s["presence_evidence"] = (
                    "fuses: DEFECTIVE set (FBP 6/11 = dummy-position "
                    "finding, cmp170hx-ref) — treat absent")
            else:
                s["presence_evidence"] = (
                    "fuses: DEFECTIVE set (FBP "
                    + "/".join(str(f) for f in _fbps)
                    + ") — defective silicon is not live memory; treat "
                      "absent")
        else:
            s["presence"] = "dark-harvested"
            s["presence_evidence"] = (
                "fuses: DISABLE set, DEFECTIVE clear — disabled stacks "
                "are not probeable without writes; presence not provable "
                "read-only")
        s["identity_gap"] = identity_gap
    cap = hbm_capacity(out.get("fbp_dis"), out.get("fbp_def"),
                       read_cfg1(out.get("bdf")))
    out["capacity"] = cap
    return out


PAGE_READ_WAIT_S = 15.0


def acquire_card(busy_wait):
    """card_lock for a page's read-only sweep. A page load queues several of
    them, so wait for a turn; while a campaign runs keep the short
    `busy_wait` — a page must never queue up behind glitch shots."""
    t0 = time.monotonic()
    while True:
        if card_lock.acquire(timeout=0.25):
            return True
        waited = time.monotonic() - t0
        if waited >= (busy_wait if GLITCH["running"] else PAGE_READ_WAIT_S):
            return False


def full_dump(bdf=None):
    """GET /api/full — returns (http_code, payload). 409 when no GA100 is
    present or the target is not GA100 silicon: never mmap/write a device
    we have not verified. The dump is stored under its CARD serial
    (dumps/sn-<serial>/<stamp>/dump.json; bdf-<bdf> when unreadable)."""
    bdf, err = resolve_target(bdf)
    if bdf is None:
        return 409, {"error": err}
    with glitch_lock:
        if GLITCH["running"]:
            # the GUI auto-loads a dump on every page open; a dump grabs
            # card_lock for a full 488-row sweep and can push classify past
            # the Goldilocks window between shots
            return 409, {"error": "campaign running — full dump refused"}
    # A page load runs several locked fuse reads back to back (layout, plan,
    # inventory): wait for a turn. Giving up after 1 s left the page on its
    # embedded, older dump.
    if not acquire_card(1.0):
        return 409, {"error": "card busy — another full dump is running"}
    try:
        # a campaign may have started during the wait (plain read: never nest
        # glitch_lock inside card_lock)
        if GLITCH["running"]:
            return 409, {"error": "campaign running — full dump refused"}
        serial, serial_src = card_serial(bdf)
        out = dump_out_dir(serial, bdf, datetime.now().strftime("%Y%m%d-%H%M%S"))
        os.makedirs(out, exist_ok=True)
        if CFG["mock"]:
            with open(CFG["mock"]) as f:
                d = json.load(f)
            d["bdf"] = bdf
            hw = os.path.join(os.path.dirname(CFG["mock"]), "hex_window_0x820000.txt")
        else:
            logs = []
            d = fd.dump_card(bdf, out, CFG["rows"], True,
                             lambda m, flush=True: logs.append(m))
            d["log"] = logs[-30:]
            hw = os.path.join(out, "hex_window_0x820000.txt")
        d.pop("hexnonzero", None)
        d["hexnonzero"] = parse_hexwindow(hw)
        d["serial"] = serial
        d["serial_source"] = serial_src
        # task 223: certify the sweep before filing — the chip witness and
        # every row must come from the certified read, never from a single
        # disturbed pass (HP incident: ten foreign-labelled "ghost cards"
        # were really this card mid-disturbance).
        if CFG["mock"]:
            d["read_stable"] = True
            d["read_passes"] = 1
            d["tail_rows"] = d.get("tail_rows") or {
                k: v for k, v in (d.get("rows") or {}).items()
                if int(k) in TAIL_ROWS}
        else:
            rows_out, stable, npass, diffs = certify_sweep(
                bdf, d.get("rows") or {})
            d["rows"] = {str(k): v for k, v in rows_out.items()}
            d["row_count"] = len(rows_out)
            d["read_stable"] = stable
            d["read_passes"] = npass
            if diffs:
                d["read_diff_rows"] = diffs
            d["nonblank_rows"] = {
                str(r): v for r, v in rows_out.items()
                if isinstance(v, int) and v not in (0x00000000, 0xFFFFFFFF)}
            try:
                d["tail_rows"] = read_tail_rows(bdf)
            except Exception as e:      # the dump itself is still good
                d["tail_rows"] = {}
                d["tail_error"] = str(e)
        d["p2p_rows"] = p2p_rows(d.get("rows") or {}, d["tail_rows"])
        d["chip"] = chip_key(d.get("rows") or {})   # 122 A1 §3
        # rev-123 B1: honest memory ceilings on EVERY saved dump —
        # live card: read the CFG1 identity now; mock/offline: use only
        # a readout the dump itself carries, else nulls with a note.
        apply_mem_ceilings(d, read_cfg1(bdf) if not CFG["mock"] else None)
        with open(os.path.join(out, "dump.json"), "w") as f:
            json.dump(d, f, default=str)
        d["dump_dir"] = out
        seed_stock_baseline(serial, d)
        return 200, d
    finally:
        card_lock.release()


TAIL_ROWS = range(488, 512)     # startup instructions; P2P lives here


def rows_read(d):
    """How many fuse rows a dump holds, the startup rows included."""
    return len({**(d.get("rows") or {}), **(d.get("tail_rows") or {})})


def read_tail_rows(bdf):
    """{row: word} of the startup instruction rows, or {} when two reads
    disagree. CMD_READ only. Kept apart from a dump's `rows`: card identity
    and the burn zone are worked out from rows 0-487."""
    bar = fd.Bar(bdf)
    try:
        en_sw = bar.rd(EN_SW_OVERRIDE)
        if en_sw:
            bar.wr(EN_SW_OVERRIDE, 0)
            time.sleep(0.05)
        try:
            a, b = ({r: read_row_via(bar.rd, bar.wr, r) for r in TAIL_ROWS}
                    for _ in range(2))
        finally:
            if en_sw:
                bar.wr(EN_SW_OVERRIDE, en_sw)
                time.sleep(0.05)
    finally:
        bar.close()
    return {str(r): v for r, v in a.items()} if a == b else {}


def p2p_rows(rows, tail):
    """{"state": "burned" | "factory" | "other", "rows": [header, data]} of
    the P2P pair in a dump, or None when the dump cannot tell."""
    try:
        from . import ga100_ff as ff
    except ImportError:
        import ga100_ff as ff
    try:
        words = [int((tail if r in TAIL_ROWS else rows)[str(r)])
                 for r in range(ff.ROW_COUNT)]
        cmds = ff.decode_iff(words, ff.iff_boundary(words))
    except (KeyError, TypeError, ValueError, ff.Refusal):
        return None
    hit = [c for c in cmds if c.address in (ff.P2P_PLM, ff.TRAP13_ACTION)]
    state = "other"
    if len(hit) == 1:
        state = {(ff.P2P_HEADER, 0xFFFFFFFF): "burned",
                 (ff.TRAP13_HEADER, ff.TRAP13_DATA): "factory"}.get(
                     tuple(hit[0].words), "other")
    return {"state": state,
            "rows": [hit[0].row, hit[0].row + 1] if len(hit) == 1 else []}


# ---------------------------------------------------------------- burn core
def read_row_via(rd, wr, row):
    """CMD_READ a row through an (rd, wr) pair. Only ever issues CMD_READ."""
    wr(FUSEADDR, row)
    c = rd(FUSECTRL)
    wr(FUSECTRL, (c & ~0x3) | CMD_READ)
    t0 = time.time()
    while time.time() - t0 < 2.0:
        c = rd(FUSECTRL)
        if ((c >> 16) & 0x1F) == 4 and (c & 3) == 0:
            return rd(FUSERDATA)
        time.sleep(0.001)
    raise RuntimeError(f"CMD_READ timeout row {row}")


CERTIFY_PASSES = 2      # re-reads after the capture (task 223)


def certify_sweep(bdf, rows, passes=CERTIFY_PASSES, sweep=None):
    """Certify a captured row sweep BEFORE the dump is filed (task 223,
    HP incident 2026-12-15: ten dumps were filed whose rows were
    disturbed mid-sweep — a cross-process macro user interleaved
    FUSEADDR writes (card_lock serializes this process only) and the
    single-pass CMD_READ sweep recorded the crosstalk as truth; each
    disturbed dump carried a different chip witness and was labelled
    foreign, hiding the card's own history).

    The capture is pass 0; the sweep is re-read up to `passes` times and
    the dump is CERTIFIED when two consecutive passes agree:
      * a re-read agrees with the capture -> the capture is filed, stable;
      * the capture never agrees but a later pair agrees -> that agreed
        pair is filed (a filed dump always matches the certified read),
        stable, with the capture's differing rows named in diff_rows;
      * no pair ever agrees -> the capture is filed anyway with
        stable=False — rows are recorded, never silently dropped.
    Returns (rows_out {int row: value}, stable, passes_done, diff_rows).
    `sweep` is injectable for tests (callable -> {row: value})."""
    keys = sorted(int(k) for k in rows)
    cap = {int(k): rows[k] for k in rows}
    if not keys:
        return cap, False, 1, []

    def _read():
        bar = fd.Bar(bdf)
        try:
            return {r: read_row_via(bar.rd, bar.wr, r) for r in keys}
        finally:
            bar.close()

    rd_pass = sweep or _read
    prev = cap
    for i in range(passes):
        try:
            cur = {int(k): v for k, v in rd_pass().items()}
        except Exception:
            return cap, False, i + 1, keys
        if cur == prev:
            diffs = sorted(r for r in keys if cap.get(r) != cur.get(r))
            return cur, True, i + 2, diffs
        prev = cur
    return cap, False, passes + 1, sorted(
        r for r in keys if cap.get(r) != prev.get(r))


def burn_window(rd, plm_cmd_bits=True):
    """THE universal burn gate — one check, every consumer (live pill,
    campaign pre-check, burn preview, arm, in-loop burn). READ-ONLY.
    EFP / FUSEWDATA_PLM are deliberately NOT checked here — arm_window
    opens them at burn time (SENSE_CTRL restores EFP; clearing
    WDATA_SECURE opens FUSEWDATA_PLM). Returns (ok, checks).

    FUSECTRL_PLM is judged on "command bits (0-1) writable": on …075 the
    PLM re-locks bit 4 seconds after Goldilocks (evidence c2b9c1a), so
    the strict 0xFFFFFFFF verdict is unattainable at burn time even
    while the card sits in Goldilocks and burns execute fine — burns
    only ever write FUSECTRL bits 0-1 and the PLM lock is per-bit; the
    readback verify still catches any hardware rejection. A caller that
    wants the historical strict verdict passes plm_cmd_bits=False."""
    checks = []

    def chk(name, off, want):
        v = rd(off)
        checks.append({"name": name, "value": v, "want": want, "ok": v == want})

    def chk_plm(name, off):
        v = rd(off)
        if plm_cmd_bits:
            checks.append({"name": name, "value": v, "want": "cmd bits open",
                           "ok": (v & 0x3) == 0x3})
        else:
            checks.append({"name": name, "value": v, "want": 0xFFFFFFFF,
                           "ok": v == 0xFFFFFFFF})

    chk("DSOV", DSOV, 0)
    chk("CRC_STATUS", CRC_STATUS, 0x55)
    chk("LOADER_120060", LOADER_120060, 0)
    chk_plm("FUSECTRL_PLM", FUSECTRL_PLM)
    chk("PRIV_MASK", PRIV_MASK, 0xFFFFFFFF)
    chk("DEBUGCTRL", DEBUGCTRL, 0)
    chk("SWIFF", SWIFF, 0)
    chk("IFF_CTRL", IFF_CTRL, 0)
    ctrl = rd(FUSECTRL)
    checks.append({"name": "FUSECTRL idle", "value": ctrl,
                   "ok": ((ctrl >> 16) & 0x1F) == 4 and (ctrl & 3) == 0})
    return all(c["ok"] for c in checks), checks


def open_fusectrl(rd, wr):
    """Open the fuse controller's access mask before a check or a burn. Some
    cards leave Goldilocks with one bit closed (0xFFFFFFFE seen), which the
    gate refuses although the card lets us open it."""
    try:
        from . import ga100_ff as ff
    except ImportError:
        import ga100_ff as ff
    return ff.open_ctrl_mask(rd, wr)


def _fusectrl_idle(rd, timeout_s):
    t0 = time.time()
    while time.time() - t0 < timeout_s:
        c = rd(FUSECTRL)
        if ((c >> 16) & 0x1F) == 4 and (c & 3) == 0:
            return True
        time.sleep(0.001)
    return False


# ---------------------------------------------------------------- burn journal
def _journal_path():
    return os.path.join(CFG["state_dir"], "burn_journal.jsonl")


def journal_append(path, event, **fields):
    """fsync'd JSONL line — ga100_burn.Journal discipline: the
    'command_may_be_issued' record must be on disk BEFORE any write that
    can latch, so a crash mid-burn leaves provable uncertainty.

    Opens in binary append+read mode and, if the file is non-empty and
    its last byte is not b"\\n", writes b"\\n" first so a torn last line
    from a crash can never be glued to the new record. The newline
    prefix and the record go out in ONE write call, then flush + fsync.
    Existing bytes are never modified or removed; record format is
    unchanged."""
    rec = {"event": event,
           "ts": datetime.now().isoformat(timespec="seconds"), **fields}
    data = (json.dumps(rec) + "\n").encode("utf-8")
    with open(path, "ab+") as f:
        f.seek(0, os.SEEK_END)
        if f.tell() > 0:
            f.seek(-1, os.SEEK_END)
            if f.read(1) != b"\n":
                data = b"\n" + data
        f.write(data)
        f.flush()
        os.fsync(f.fileno())


def journal_card_fields(bdf, rd=None, wr=None):
    """Card identity for EVERY journal event (evidence 122 A1 §2):
    {'bdf':…, 'serial':…, 'chip':…}. chip = the unwritable chip-identity
    key (primary), serial = the InfoROM board serial (secondary). chip is
    None when the witness cannot be read — the event is then 'unattributed'
    at read time and never merged into a chip-attributed history. An open
    fuse macro (rd/wr) is used directly; otherwise the lock-guarded
    read_die_id path, skipped while card_lock is held (never deadlock a
    journal write behind a burn)."""
    serial = None
    try:
        serial = card_serial(bdf)[0]
    except Exception:
        pass
    chip = None
    try:
        if rd is not None and wr is not None:
            chip = _chip_key_via_macro(rd, wr)
        elif not card_lock.locked():
            rows, _err = read_die_id(bdf)
            chip = chip_key(rows) if rows else None
    except Exception:
        chip = None
    return {"bdf": bdf, "serial": serial, "chip": chip}


def journal_doubt(path, chip=None):
    """None when THIS CARD's burn history is clear, else why it is not:
    {reason: unverified|damaged|unreadable, row, word, ts}. "unverified" =
    the last unresolved event is a command_may_be_issued — the CMD_WRITE may
    have latched without a readback, so the next burn must not proceed
    blindly.

    PER-CHIP GATE (evidence 122 A1 §6 — safety critical): with `chip`
    passed AND at least one chip-stamped row event in the journal, events
    stamped with a DIFFERENT chip key (another card that sat in this slot)
    never flip this card's state — a foreign burn can neither set nor
    CLEAR the gate. Events with NO chip key are unknown and
    refuse-on-unknown applies: an unknown command sets uncertain; an
    unknown verified/card_stopped NEVER clears it (uncertainty stays).
    A journal with NO stamped events at all (pure legacy) keeps the
    slot-wide walk — the report lists those events under 'unattributed'
    so the reader sees the widened uncertainty.

    DAMAGED LINES: the file is read as bytes and split on b"\\n"; lines
    empty after strip() are skipped. A line is DAMAGED if strict UTF-8
    decoding or json parsing fails, if it is not a dict, or if its
    "event" is not a string. A damaged line raises doubt at its
    position in the walk, in both per-chip and slot-wide mode, because it
    may hide a command for this card; it is cleared only by the existing
    rules — a later verified/card_stopped event for this card (never by a
    foreign or unstamped event in per-chip mode). FileNotFoundError
    is clear (new install, no burns); any other OSError is
    'unreadable' (the journal cannot be read, so uncertainty cannot be ruled
    out)."""
    try:
        with open(path, "rb") as f:
            data = f.read()
    except FileNotFoundError:
        return None
    except OSError:
        return {"reason": "unreadable", "row": None, "word": None,
                "ts": None}
    kinds = ("command_may_be_issued", "verified", "card_stopped")
    evs = []
    stamped = False
    for line in data.split(b"\n"):
        if not line.strip():
            continue
        try:
            ev = json.loads(line.decode("utf-8"))
        except (ValueError, RecursionError):
            evs.append(None)          # damaged: keeps its place in the walk
            continue
        if not isinstance(ev, dict) or not isinstance(ev.get("event"), str):
            evs.append(None)
            continue
        evs.append(ev)
        if ev.get("chip") is not None and ev.get("event") in kinds:
            stamped = True
    per_chip = chip is not None and stamped
    doubt = None
    # Older versions logged no chip key. Such a command is settled only by
    # the very next row event, when that confirms the same row and word; the
    # doubt from before it then counts again.
    loose = None
    for ev in evs:
        if ev is None:
            doubt = {"reason": "damaged", "row": None, "word": None,
                     "ts": None}
            continue
        evk = ev.get("event")
        if per_chip:
            ev_chip = ev.get("chip")
            if ev_chip is not None and ev_chip != chip:
                continue          # foreign card — not this card's state
            if ev_chip is None:
                # unknown witness: may raise, must NEVER clear
                if evk == "command_may_be_issued":
                    loose = (ev, doubt)
                    doubt = {"reason": "unverified",
                             "row": ev.get("row"), "word": ev.get("after"),
                             "ts": ev.get("ts")}
                elif evk == "verified" and loose:
                    cmd, was = loose
                    if ev.get("row") is not None \
                            and ev.get("word") is not None \
                            and (ev.get("bdf"), ev["row"], ev["word"]) == \
                            (cmd.get("bdf"), cmd.get("row"), cmd.get("after")):
                        doubt = was
                    loose = None
                continue
            if evk in kinds:
                loose = None
        if evk == "command_may_be_issued":
            doubt = {"reason": "unverified",
                     "row": ev.get("row"), "word": ev.get("after"),
                     "ts": ev.get("ts")}
        elif evk in ("verified", "card_stopped"):
            doubt = None
    return doubt


def journal_uncertain(path, chip=None):
    """Return whether the journal has an unresolved burn for this card."""
    return journal_doubt(path, chip) is not None


def _gpio_strobe(rd, wr, saved_gpio, high):
    """GPIO19 program strobe, mirroring ga100_burn.gpio: masked write
    (normal mux, push-pull enable, out=high), TRIGGER pulse, poll bit0
    clear. write_checked semantics on the GPIO write — verify the masked
    latch once, no retry."""
    value = (saved_gpio & ~GPIO_MASK) | 0x2000 | (0x1000 if high else 0)
    wr(GPIO_REG, value)
    actual = rd(GPIO_REG)
    if actual & GPIO_MASK != value & GPIO_MASK:
        raise RuntimeError(f"GPIO write did not latch at 0x{GPIO_REG:x}: "
                           f"requested 0x{value:08X}, read 0x{actual:08X}")
    wr(GPIO_TRIGGER, 1)
    t0 = time.time()
    while rd(GPIO_TRIGGER) & 1:
        if time.time() - t0 > 2.0:
            raise RuntimeError("GPIO update timed out (TRIGGER bit0 stuck)")
        time.sleep(0.0001)


def burn_image_verify(rd, wr, burned):
    """Whole-image check after a multi-record burn (ref:
    read_rows(passes=2) == final_rows). Two passes over every burned row,
    compared against the intended values."""
    for _ in range(2):
        for row, want in burned:
            if read_row_via(rd, wr, row) != want:
                return False
    return True


def arm_window(rd, wr):
    """Open the write path inside a verified window, mirroring ga100_burn.arm.
    SENSE_CTRL (FUSECTRL=CMD_SENSE) restores EFP (PROGRAM_EN); it is issued
    AT MOST ONCE per burn attempt (no-retry rule) and ONLY from real burn
    execution — never from probe / poller / burn_check / fusedump paths.
    Returns (ok, checks) with the window checks first, arm checks appended.
    FUSECTRL_PLM is checked relaxed (cmd bits only): the …075 PLM re-lock
    of bit 4 seconds after Goldilocks must not veto a burn the hardware
    still accepts (see burn_window docstring)."""
    open_fusectrl(rd, wr)
    ok, checks = burn_window(rd, plm_cmd_bits=True)
    if not ok:
        return False, checks          # never SENSE into a bad window
    if rd(EFP) != 1:
        wr(FUSECTRL, CMD_SENSE)
        checks.append({"name": "SENSE_CTRL issued", "value": CMD_SENSE,
                       "want": "idle", "ok": True})
        if not _fusectrl_idle(rd, 2.0):
            checks.append({"name": "SENSE idle", "value": rd(FUSECTRL),
                           "want": "idle", "ok": False})
            return False, checks
        open_fusectrl(rd, wr)
        ok, rechecks = burn_window(rd, plm_cmd_bits=True)   # SENSE can disturb the window
        checks.extend(rechecks)
        if not ok:
            return False, checks          # failed re-check is fatal
    efp = rd(EFP)
    checks.append({"name": "EFP", "value": efp, "want": 1, "ok": efp == 1})
    pdis = rd(PROGRAM_DIS)
    if pdis != 0:
        # D5 (Allspark Part 3 §4, The Lab): the glitch can leave
        # OPT_DIS_PROGRAM set. OPT_* are volatile shadows, host-writable
        # under EN_SW_OVERRIDE and reverted by power cycle — restore it
        # ONCE (never retry), re-read; if it stays set the abort stands.
        # 178 item 5: the EN raise and the shadow write sit inside
        # try/finally — an exception anywhere in the block must not leak
        # EN=1; the finally restores the pre-raise value on EVERY exit
        # path (only when the raise actually changed it).
        en_saved = rd(EN_SW_OVERRIDE)
        try:
            if en_saved != 1:
                wr(EN_SW_OVERRIDE, 1)
                time.sleep(0.05)
            wr(PROGRAM_DIS, 0)
            time.sleep(0.05)
            pdis = rd(PROGRAM_DIS)
        finally:
            if en_saved != 1:
                wr(EN_SW_OVERRIDE, en_saved)
                time.sleep(0.05)
    checks.append({"name": "PROGRAM_DIS", "value": pdis, "want": 0, "ok": pdis == 0})
    if efp != 1 or pdis != 0:
        return False, checks
    # WDATA_SECURE / SBFE are shadow registers: host-writable ONLY under
    # EN_SW_OVERRIDE (same rule the PROGRAM_DIS block above documents).
    # Writing them with EN restored to 0 is SILENTLY IGNORED on …075 —
    # FUSEWDATA_PLM then stays 0xFFFFFF8F and every burn aborts (root
    # cause of the 4-round "guard failure", named at last 17:53:35).
    en2 = rd(EN_SW_OVERRIDE)
    # 178 item 5: everything from the EN raise to the last shadow write
    # sits inside try/finally — the raise is restored on EVERY exit path
    # (abort, success, exception). The two former inline restore sites
    # are gone; this finally is the only restore in the section.
    try:
        if en2 != 1:
            wr(EN_SW_OVERRIDE, 1)
            time.sleep(0.05)
        wr(WDATA_SECURE, 0)                   # opens FUSEWDATA_PLM
        wr(SBFE, 0)
        ws = rd(WDATA_SECURE)
        checks.append({"name": "WDATA_SECURE", "value": ws, "want": 0,
                       "ok": ws == 0})
        if ws != 0:
            return False, checks
        # FUSEWDATA_PLM MUST be read with EN_SW_OVERRIDE=1 still raised — the
        # proven burn tool checks the write-data privilege inside its EN=1
        # bracket. It is the write-data BUFFER's erased-state view: a stale 0
        # bit from an earlier write attempt keeps it below all-open (…9272
        # vetoed three campaigns at 0xFFFFFF7F — bit 7 residue; the position
        # MOVES between reads because it is residue, not a lock). Clear the
        # residue with a shadow write of all-ones while EN=1 — same shadow
        # path as the SBFE/WDATA_SECURE writes above, no CMD bit touched, so
        # no fuse command can issue; if the write is ignored we still abort.
        if rd(FUSEWDATA_PLM) != 0xFFFFFFFF:
            wr(FUSEWDATA_PLM, 0xFFFFFFFF)
        plm = 0
        for _try in range(12):
            plm = rd(FUSEWDATA_PLM)
            if plm == 0xFFFFFFFF:
                time.sleep(0.05)
                if rd(FUSEWDATA_PLM) == 0xFFFFFFFF:
                    break
            time.sleep(0.08)
    finally:
        if en2 != 1:
            wr(EN_SW_OVERRIDE, en2)
            time.sleep(0.05)
    checks.append({"name": "FUSEWDATA_PLM", "value": plm, "want": 0xFFFFFFFF,
                   "ok": plm == 0xFFFFFFFF})
    return plm == 0xFFFFFFFF, checks


def burn_execute(rd, wr, row, value, old, bdf, journal=None,
                 ack_uncertain=False, kind="ff",
                 pass_no=None, boot_id=None) -> dict:
    """Guarded single-row burn mirroring ga100_burn.program per row.
    FF records (chain field bits 0-4 nonzero) burn TWO-STEP like operator:
    step A latches the word with chain bits cleared (chain=0 = inert),
    verifies, then step B ORs in only the chain bits and verifies — a
    partial landing never arms a record. Non-FF words (chain field 0)
    keep the single latching write. kind="direct" (main-array/FPF delta
    rows <222) and kind="iff" (SS0/SS1 macro words) FORCE the single
    write — razk burned those as single delta writes; the two-step split
    is an FF-record hazard control only.
    Returns report dict. NEVER retries. Order: driver-unbound, journal
    uncertainty, GPIO19 preflight, window+arm, row read/old-match,
    fsync'd journal, EN=1 raise, GPIO19-high + TRIGGER bracket around
    ADDR/WDATA(delta)/CMD_WRITE, GPIO-low in finally, readback with EN
    cleared, EN restore in finally. GPIO/TRIGGER/EN=1 writes exist ONLY
    here — never in probe / poller / burn_check / fusedump / mock."""
    rep = {"row": row, "value": value, "old": old}
    never = never_write_reason(row, value, kind)
    if never:
        rep["result"] = f"ABORT — {never} (no writes issued)"
        return rep
    bound = driver_of(bdf)                    # ref bar.require_unbound
    if bound:
        rep["result"] = (f"ABORT — driver '{bound}' is bound to {bdf}; "
                         "unbind first (no writes issued)")
        return rep
    # Card identity for EVERY event this burn writes (evidence 122 A1 §2 /
    # A3(b)): computed ONCE here over the open fuse macro, stamped on the
    # command and both verified appends below. boot_id is always recorded
    # (caller's value wins; the report's 'PASS ?' heading was only ever
    # the honest answer for pre-fix legacy events).
    ident = {"bdf": bdf, "serial": None, "chip": None}
    if journal:
        ident = journal_card_fields(bdf, rd, wr)
    boot = boot_id or _boot_id()
    stamp = dict(ident, **{"pass": pass_no, "boot_id": boot})
    if journal and journal_uncertain(journal, chip=ident["chip"]) \
            and not ack_uncertain:
        rep["result"] = ("ABORT — uncertain burn state — resolve journal "
                         "(unresolved command_may_be_issued or damaged "
                         "journal line)")
        rep["journal_uncertain"] = True
        return rep
    saved_gpio = rd(GPIO_REG)                 # ref preflight GPIO19 check
    if saved_gpio & 0xFF or saved_gpio & (0x1000 | 0x8000 | 0x40000):
        rep["result"] = (f"ABORT — GPIO19 preflight: 0x{saved_gpio:08X} — "
                         "GPIO19 must have its normal mux, non-inverted "
                         "push-pull output and low latch (no writes issued)")
        return rep
    # 178 item 5: the saved EN value is read BEFORE the first EN raise of
    # the call chain (arm_window raises EN transiently inside). The old
    # post-arm read let a leaked EN=1 become the "saved" value — the leak
    # then self-perpetuated across burns.
    saved_en = rd(EN_SW_OVERRIDE)
    try:
        ok, checks = arm_window(rd, wr)
        rep["guards"] = checks
        if not ok:
            # name the failing checks — an abort without a cause is how this
            # bug hid for four rounds (2026-11-28)
            bad = [f"{c['name']}(got {c.get('value')!r} want {c.get('want')!r})"
                   for c in checks if not c["ok"]]
            rep["result"] = ("ABORT — guard failure (no Goldilocks window): "
                             + (", ".join(bad) or "arm checks failed"))
            return rep
        wr(EN_SW_OVERRIDE, 0)                     # EN cleared for reads
        time.sleep(0.05)
        gpio_touched = False
        try:
            cur = read_row_via(rd, wr, row)
            rep["row_before"] = cur
            if cur == value and (value & old) == old and value != old:
                # partial-campaign recovery: this row latched in an earlier
                # aborted run — success with zero latching writes, so a
                # mirror-pair partner can still complete the campaign.
                rep["result"] = "ALREADY BURNED"
                if journal:
                    journal_append(journal, "verified", row=row, word=value,
                                   **stamp)
                return rep
            if cur != old:
                rep["result"] = (f"ABORT — row {row} reads 0x{cur:08X}, "
                                 f"expected old 0x{old:08X}")
                return rep
            delta = value & ~cur & 0xFFFFFFFF     # ref writes the delta, not the value
            rep["delta"] = delta
            # TWO-STEP FF burn (operator-proven, evidence 60 §2: every FF record in
            # operator-batch2 is two steps on one row). Chain field = bits 0-4;
            # chain=0 is NULL — the fuse walk ignores the row, so a step-A word
            # is INERT. Step A lands the word with the chain bits cleared and
            # verifies; step B ORs in ONLY the chain bits and verifies. A
            # partial landing can therefore never arm a garbage record
            # (evidence 61 D4: single-write partial 0x201 = chain+block with
            # data 0x0000 unmasks dead FBPA22/23 — the Nov-24 brick). Non-FF
            # records (chain field 0: FPF/column writes) keep the single write.
            chain = (value & 0x1F) if kind == "ff" else 0
            targets = [value & ~0x1F, value] if chain else [value]
            expected = cur
            rep["steps"] = []
            for k, want in enumerate(targets):
                step = "AB"[k] if chain else ""
                sdelta = want & ~expected & 0xFFFFFFFF
                if journal:
                    # synced BEFORE FUSE_EN can be raised (ref program())
                    journal_append(journal, "command_may_be_issued", row=row,
                                   before=expected, delta=sdelta, after=want,
                                   **stamp)
                rep["command_issued"] = True
                wr(EN_SW_OVERRIDE, 1)             # ref write_checked(EN, 1)
                en_rb = rd(EN_SW_OVERRIDE)
                if en_rb != 1:
                    rep["result"] = (f"ABORT — EN_SW_OVERRIDE did not latch: "
                                     f"requested 1, read 0x{en_rb:08X}")
                    return rep
                gpio_touched = True
                try:
                    try:
                        _gpio_strobe(rd, wr, saved_gpio, True)
                        wr(FUSECTRL, 0)
                        wr(FUSEADDR, row)
                        wr(FUSEWDATA, sdelta)
                        wr(FUSECTRL, CMD_WRITE)
                        if not _fusectrl_idle(rd, 2.0):
                            rep["result"] = "ABORT — CMD_WRITE did not return to IDLE"
                            return rep
                    finally:
                        _gpio_strobe(rd, wr, saved_gpio, False)
                except RuntimeError as e:
                    rep["result"] = f"ABORT — {e}"
                    return rep
                wr(EN_SW_OVERRIDE, 0)
                time.sleep(0.05)
                rb = read_row_via(rd, wr, row)
                rep["readback"] = rb
                rep["steps"].append({"step": step, "word": want,
                                     "delta": sdelta, "readback": rb})
                if rb != want:
                    # STOP, no retry (ref program readback gate). A failed
                    # step A leaves chain=0 — the record stays INERT and the
                    # arm step is never issued.
                    rep["result"] = (
                        f"VERIFY FAIL — readback does not match" if not chain
                        else f"VERIFY FAIL — step {step} readback 0x{rb:08X} "
                             f"!= 0x{want:08X}; STOP, no "
                             + ("arm step" if k == 0 else "retry"))
                    return rep
                if journal:
                    journal_append(journal, "verified", row=row, word=want,
                                   **stamp)
                expected = want
            rep["result"] = "VERIFY OK"
            # predicted-vs-actual: re-read the burned row and re-run the
            # last-wins collision scan AFTER verify (read-only here — the
            # write sequence above is unchanged in kind)
            # The burn is already verified and journaled: a failed scan here
            # is reported, never raised over the VERIFY OK.
            try:
                rep["after_state"] = burn_after_state(rd, wr, row, value)
            except RuntimeError as e:
                rep["after_state"] = {"row": row, "readback": rb,
                                      "collisions": [], "last_wins": None,
                                      "error": f"post-burn scan failed: {e}"}
            return rep
        finally:
            if gpio_touched:                      # ref finally: restore GPIO19
                wr(GPIO_REG, saved_gpio)
                wr(GPIO_TRIGGER, 1)
            wr(EN_SW_OVERRIDE, saved_en)
            time.sleep(0.05)
    finally:
        # 178 item 5: EN-restore guarantee for EVERY path from the first
        # EN raise to the last latching-write opportunity (burn_execute
        # docstring contract). CHECK FIRST: the inner finally above
        # restores unconditionally on its paths, so a matching read here
        # means no second write (no double-restore). On a mismatch: exactly
        # ONE restore attempt + one re-read (no-retry doctrine); a
        # persistent mismatch is journaled loudly — never silent, never a
        # loop. A failing rd/wr here propagates as-is (loud).
        cur_en = rd(EN_SW_OVERRIDE)
        if cur_en != saved_en:
            wr(EN_SW_OVERRIDE, saved_en)
            time.sleep(0.05)
            cur_en = rd(EN_SW_OVERRIDE)
            if cur_en != saved_en and journal:
                journal_append(journal, "en_restore_failed", row=row,
                               word=value, got=cur_en, **stamp)


# ---------------------------------------------------------------- FF placement policy
# FF record field map (verified, see ff_decode below): block = bits[15:6].
FF_MAX_BLOCK = 0x3FF   # widest value the 10-bit block field can hold


def ff_last_row_for_record(values):
    """(chain, block) -> last FF row holding a live record for that record.

    The controller replays FF records in row order and the LAST record per
    (chain, block) wins (ga100_ff.decode keys blocks[(chain, block)] — the
    same key _ff_collisions/_ff_field_plane and the receipts/sheet lookups
    already use), so a new record only needs a blank row strictly after
    THIS chain's last row for its block — not after every row of that
    block across all chains. That is what lets an already-burned card
    (records scattered to the end of the zone) still place new records in
    its blank rows, without a chain-2 record of the same block number
    needlessly clamping chain-1 placement (rev-123 B3: chain-1 block
    14's last record is row 248 even where chain-2 block 14 sits at 249).

    JSON keys are 'ch<chain>b<block>' (matches the _FS_ROWS word-key
    schema, e.g. 'ch1b14'). Words skipped (not chain/block/data records):
      * IFF markers — bit 5 set. An IFF word is the invalidation flag, not
        a block record (ff_policy refuses burning one; ff_decode_if skips
        it for the same reason).
      * chain 0 / chain 31 — the decoder walk ignores them (ga100_ff.
        decode).
      * words whose block field exceeds FF_MAX_BLOCK — defensive guard:
        the field is masked to 10 bits, so this cannot fire today.
    """
    out = {}
    for r, v in (values or {}).items():
        if v in (0, 0xFFFFFFFF) or (v >> 5) & 1:
            continue
        ch = v & 0x1F
        if ch in (0, 31):   # walk ignores chain-0/31 words (ga100_ff.decode)
            continue
        blk = (v >> 6) & FF_MAX_BLOCK
        if blk > FF_MAX_BLOCK:
            continue
        key = f"ch{ch}b{blk}"
        if r > out.get(key, FF_START - 1):
            out[key] = r
    return out


def ff_layout_from_occupied(occupied, values=None):
    """Zone math for a set of occupied FF rows — single source for the live
    card scan (ff_layout) and for saved-dump browsing (dumps_get embeds it
    so the client's row assignment names exact rows with no card present).
    Zone bounds follow the same CFG reserves as the burn-time policy.

    `values` ({row: word} for the occupied rows) enables the per-record
    last-row map; without it last_row_for_record is empty and callers fall
    back to the conservative global rule.

    The GLOBAL burn zone is a display heuristic only (task 31): on a card
    whose records are scattered to the end of the FF region it collapses
    (start > end). It is then reported as the canonical empty range
    [zone_end + 1, zone_end] with global_zone_empty set — never inverted —
    while per-block placement still has every blank row after each block's
    own last record."""
    last_occ = max(occupied) if occupied else FF_START - 1
    # Decoder boundary from the card's OWN rows (rev-105, …075 brick
    # 2026-11-28): the first burned row whose word has bit5 set is the IFF
    # terminator — IFF_RECORD.start points there, the FF decoder consumes
    # rows BELOW it, and rows from it up execute as pre-firmware IFF
    # instructions. A stock card has no bit5 row in the region and keeps
    # the full 222-487 window.
    dec_end = FF_END
    for r in sorted(occupied):
        v = (values or {}).get(r)
        if isinstance(v, int) and (v >> 5) & 1:
            dec_end = r - 1
            break
    tail = CFG["ff_tail_reserve"]
    sm = CFG["ff_sm_reserve"]
    zone_start = last_occ + 1 + CFG["ff_buffer"]
    sm_start = FF_END - tail - sm + 1
    zone_end = min(sm_start - 1, dec_end)
    global_zone_empty = zone_start > zone_end
    if global_zone_empty:
        zone_start = zone_end + 1
    return {
        "ff_start": FF_START, "ff_end": FF_END,
        "ff_dec_end": dec_end,
        "occupied_count": len(occupied), "last_occupied": last_occ,
        "buffer": CFG["ff_buffer"], "sm_reserve": sm, "tail_reserve": tail,
        "burn_zone": [zone_start, zone_end],
        "sm_zone": [sm_start, FF_END - tail],
        "revert_zone": [FF_END - tail + 1, FF_END],
        "free_in_zone": max(0, zone_end - zone_start + 1),
        "global_zone_empty": global_zone_empty,
        "occupied_rows": sorted(occupied),
        "last_row_for_record": ff_last_row_for_record(values),
    }


def ff_layout_from_rows(rows):
    """Layout from a rows map (str(row) -> value) with the same occupancy
    filter as the live scan: only FF-region rows with a value other than
    blank (0 / 0xFFFFFFFF) count as occupied."""
    occupied = []
    values = {}
    for k, v in (rows or {}).items():
        try:
            r = int(k)
        except ValueError:
            continue
        if FF_START <= r <= FF_END and isinstance(v, int) \
                and v not in (0, 0xFFFFFFFF):
            occupied.append(r)
            values[r] = v
    return ff_layout_from_occupied(occupied, values)


def ff_layout(bdf=None):
    """Scan the FF record region (rows 222-487) and compute the safe burn
    layout: boot FFs | buffer | BURN ZONE | SM re-disable reserve | revert tail.

    The rules this encodes (each one learned the hard way):
      * burns go only into blank rows — never touch boot FFs
      * placement is PER BLOCK last-wins (task 31): a new record for block
        B lands strictly after the last row holding a record for block B —
        the global burn zone below is a display heuristic, not the
        placement bound, because an already-burned card scatters records
        to the end of the zone while its blank rows stay usable
      * the tail stays empty for corrections/reverts — a wrong value can only
        be fixed by burning a LATER record (last record per block wins), so
        attempts are finite
      * rows are reserved for re-disabling SMs that turn out actually bad.
    """
    bdf, err = resolve_target(bdf)
    if bdf is None:
        # ff_layout writes EN_SW_OVERRIDE + FUSECTRL CMD_READs through
        # fd.Bar — never point those at an arbitrary PCI device
        return {"error": err}
    occupied = []
    values = {}
    if CFG["mock"]:
        try:
            with open(CFG["mock"]) as f:
                rows = json.load(f).get("rows", {})
        except Exception:
            rows = {}
        L = ff_layout_from_rows(rows)
        L["bdf"] = bdf
        return L
    else:
        if not acquire_card(2.0):
            return {"error": "card busy (campaign or dump in progress)"}
        try:
            bar = fd.Bar(bdf)
            try:
                rd, wr = bar.rd, bar.wr
                en_sw = rd(EN_SW_OVERRIDE)
                if en_sw != 0:
                    wr(EN_SW_OVERRIDE, 0)
                    time.sleep(0.05)
                try:
                    for r in range(FF_START, FF_END + 1):
                        try:
                            v = read_row_via(rd, wr, r)
                        except RuntimeError as e:
                            # fail closed: a skipped row would look blank
                            # and hide the record it holds
                            return {"error": f"fuse row {r} is unreadable "
                                             f"({e}) — no safe layout"}
                        if v not in (0, 0xFFFFFFFF):
                            occupied.append(r)
                            values[r] = v
                finally:
                    if en_sw != 0:
                        wr(EN_SW_OVERRIDE, en_sw)
                        time.sleep(0.05)
            finally:
                bar.close()
        finally:
            card_lock.release()
    L = ff_layout_from_occupied(occupied, values)
    L["bdf"] = bdf
    return L


def inventory_api(bdf=None):
    """GET /api/inventory — semantic feature inventory, read-only.

    Runs the vendored ff planner's capture + inventory layer against the
    live card: decodes the physical fuse array together with every
    option/CP/repair/speed readout and reports each unlockable feature as
    available / blocked / at-target, with the evidence lines the CLI would
    print. Capture uses the same EN_SW_OVERRIDE read bracket as the rest
    of the console; nothing is programmed and the bracket is restored.

    Mock behaviour (P3, simple-mode feature picker): the picker renders
    its cards (one per FEATURES name — devid included since task 202) from
    this endpoint, and the demo bench must be able to
    drive it end-to-end, so in --mock mode the inventory computes from the
    --mock dump through the planner's OWN offline reader — the exact
    capture pattern of ff_plan_api's mock branch (ff_mock_snapshot), no
    BAR ever opened. The hardware path below is untouched: the same
    driver-bound refusal, the same card_lock 3 s bracket and capture
    bracket, and the same per-feature status derivation.
    """
    bdf, err = resolve_target(bdf)
    if bdf is None:
        return {"error": err}
    if CFG["mock"]:
        # Mirror ff_plan_api's snapshot capture exactly: import the
        # vendored planner, rebuild the Snapshot from the mock dump.
        try:
            from . import ga100_ff as ff
        except ImportError:
            import ga100_ff as ff
        snap, merr = ff_mock_snapshot(ff, bdf)
        if snap is None:
            return {"error": merr}
        # same honest error channel the hardware branch keeps: a planner
        # exception becomes {"error": ...}, never a bare 500
        try:
            return _inventory_payload(ff, snap, bdf)
        except Exception as e:
            return {"error": f"{type(e).__name__}: {e}"}
    drv = driver_of(bdf)
    if drv:
        return {"error": f"{bdf} is bound to {drv}; the feature inventory "
                         "reads BAR0 directly and needs the card unbound"}
    if not acquire_card(3.0):
        return {"error": "card busy — another fuse operation holds the lock"}
    bar = None
    try:
        try:
            from . import ga100_ff as ff
        except ImportError:
            import ga100_ff as ff
        bar = ff.LinuxBar(bdf)
        snap = ff.capture(bar)
        return _inventory_payload(ff, snap, bdf)
    except Exception as e:
        # 226b (226R AREA 3): the translated lock Refusal must reach the
        # face as its own sentence — the class-name prefix below ("Refusal:
        # ...") broke the busy recognisers on this path. isinstance-by-name
        # instead of `except ff.Refusal`: ff can be unbound here when the
        # import itself failed inside the try.
        if type(e).__name__ == "Refusal":
            return {"error": str(e)}
        return {"error": f"{type(e).__name__}: {e}"}
    finally:
        if bar is not None:
            try:
                bar.close()
            except Exception:
                pass
        card_lock.release()


# ---- task 71 (rev-70-detaildata.md S1/S2): ADDITIVE teaching fields
# on /api/inventory. Pure derived labels computed next to the existing
# per-feature loop — no recipe, guard, budget or queue line is touched.
# `pass` mirrors the client PASSMAP server-side (3 = identity stage);
# `source` lifts provenance VERBATIM from the planner's own notes/docs,
# never invented; `fields` decodes the FIELDS/COLUMN_* constants already
# loaded in the module (row/bit for native columns, chain/start/width for
# chain fields — supplies the sheet's ROW section before any plan exists).
_FF_PASS = {"sms": 1, "vram": 1, "pcie": 1, "p2p": 1,
            "nvlink": 2, "mig": 2, "nvdec": 2, "nvjpg": 2, "ofa": 2,
            "sm_speed": 2, "ecc": 2, "opengl": 2, "vgx": 2, "devid": 3,
            # task 182 (177 §1): identity stage, beside devid.
            "ss_override": 3}
# ---- task 105: provenance is BINARY by owner rule (requirement 6) -------
# Every sheet row's source is EITHER a dated bench record ("verified burn —
# <evidence JSON name + date>") OR the canonical unlock guide ("ALLSPARK.md
# §Part-N" + section name). No third kind, no code paths, no constant-name
# phrasing.
# Bench record: rev-65-fresh-dump-20261127-163538.json — dump started
#   2026-11-27T16:35:38; the burned recipe words verified inside it this
#   session (chain1 blocks 5,6,7,8,9,11-16,19,20,23,26,27 at rows
#   294-309 — block 17 has no 65-record row, GPU1-only burn per its dict
#   note — chain2 blocks 39/47/49 at rows 310-312).
# Guide: vfi-compare repo docs/ALLSPARK.md — the FF
#   stream and the column-fuse table live in "Part 4: the ordered burn".
_FS_BURN = "verified burn — 65-fresh-dump-20261127"
_FS_SPARK4 = "ALLSPARK.md §Part-4: the ordered burn"
# task 182 (177 §4 source tag; 180 HIT-1/§1 naming): the GPU2 bench
# record — the card WITH the pre/post dump pair (serial 1000000000001 per
# 169 §1.4; serial-only prose in all new text, never label dumps
# GPU2a/GPU2b). Readback dump sn-1000000000001/20261204-001544: post-burn
# rows 484-487 = the tuple, crc_ok true. The stored tag renders
# "tested recipe" via the /^verified burn — / predicate (gui.py
# dsMiniSource). 180 HIT-2: the moved boundary is proven from the ROWS of
# post dumps (bit5 only at 484/486); 0x01FB01E4 is cited only from
# 1000000000002/20261130-152002 and 1000000000003/20261201-135739.
_FS_GPU2 = ("verified burn — GPU2 burn journal + dump 20261204-001544 "
            "(2026-12-04)")
# task 228 (OWNER RULING 2026-12-16: "if we have burned it on any gpu and
# it has not bricked it then it should be deemed as a successful test"):
# the TESTED_ANY class — a word burned on a REAL card whose post-burn dump
# proves the card survived holding the burned word. Corpus audit
# (evidence/228-ladder.md, HP burn journal + dumps store, word-level
# byte comparison): all six OPT_* direct rows of the ecc feature were
# burned on real cards and survived —
#   sn-1000000000002  burned 2026-11-30T10:01:06-08, post-burn dump
#                     20261130-100146 holds all six words (pre-burn dump
#                     20261126-221414 proves the burns MOVED the words);
#   sn-1000000000003  burned 2026-12-01T13:07:48-50, post-burn dump
#                     20261201-130853 holds all six words;
#   sn-1000000000001  burned rows 2/3/48/49 2026-12-04T00:12:58-59,
#                     post-burn dump 20261204-001544 holds those words.
# The raw tag keeps the survival evidence NAMES verbatim (227c zip-audit
# contract: machine tags are exact lineage strings — this is a NEW class
# with its own raw form, never a relabel of an existing one).
_FS_ANY_TTU = ("burned-anywhere survived — ALLSPARK.md §Part-4 word; "
               "post-burn dumps sn-1000000000002/20261130-100146, "
               "sn-1000000000003/20261201-130853, "
               "sn-1000000000001/20261204-001544")
_FS_ANY_ECC = ("burned-anywhere survived — ALLSPARK.md §Part-4 word; "
               "post-burn dumps sn-1000000000002/20261130-100146, "
               "sn-1000000000003/20261201-130853")
# both DEVID words read back in post-burn dumps of seven cards; three named
_FS_ANY_DEVID = ("burned-anywhere survived — ALLSPARK.md §Part-4 word; "
                 "post-burn dumps sn-1000000000004/20261203-153409, "
                 "sn-1000000000001/20261204-001544, "
                 "sn-1000000000002/20261130-152002")
_FS_ANY_REMAP = _FS_ANY_TTU  # the same three post-burn dumps prove 48/49
# rev-121b P3a: a third PROVENANCE kind exists after all — the value
# is this card's planner output and has NO landing in any master stream.
# Binary rule holds (bench record | guide); this names neither because
# neither claims the word, and saying so is the honest source.
_FS_PLAN = "planner-derived — not in master stream"
# task-128 W2: the planner-derived kind split by DERIVATION INPUT —
# block 27's queued word is computed from this card's LIVE defect words
# (TPC_DEFECTIVE_GPC5 readout), the same provenance KIND as block 13
# (planner output with no master-stream landing), named so the ROW line
# agrees with the feature-level section (owner review round 4).
_FS_PLAN_DEFECT = ("planner-derived (derived from live defect words) "
                   "— not in master stream")
_FF_SOURCE = {
    "sms": [_FS_BURN],
    "vram": [_FS_BURN],
    "pcie": [_FS_BURN],
    "nvlink": [_FS_BURN],
    "mig": [_FS_BURN],
    "nvdec": [_FS_BURN],
    "nvjpg": [_FS_BURN],
    "ofa": [_FS_BURN],
    "sm_speed": [_FS_SPARK4],
    # task 228: the ecc feature's six OPT_* direct rows were burned on
    # real cards and survived (see _FS_ANY_* above) — the feature-level
    # source carries the survival-tested tags, not the bare guide tag.
    "ecc": [_FS_ANY_TTU, _FS_ANY_ECC, _FS_ANY_REMAP],
    "opengl": [_FS_SPARK4],
    "vgx": [_FS_SPARK4],
    "p2p": [_FS_SPARK4],
    "devid": [_FS_ANY_DEVID],
    # task 182: the GPU2 bench record (177 §4 verbatim; renders
    # "tested recipe" — the binary provenance rule: one feature cannot
    # carry sm_speed's guide source AND this bench record, which is why
    # ss_override is a NEW feature and not an sm_speed extension).
    "ss_override": [_FS_GPU2],
}


def _feature_fields(ff, feature, specs):
    """ADDITIVE decode for /api/inventory (task 71 / S4): the field
    coordinates a feature's recipe sits on — chain fields from FIELDS via
    the feature's own targets, native-column row/bit from the COLUMN_*
    tables. Read-only; invents nothing (empty list where the recipe has
    no static coordinates, e.g. the p2p IFF retarget)."""
    out = []
    for fname in feature.targets:
        spec = specs.get(fname)
        if spec is None:
            continue
        out.append({"name": spec.name, "chain": spec.chain,
                    "start": spec.start, "width": spec.width})
    for cf in ff.COLUMN_FEATURES.get(getattr(feature, "name", ""), ()):
        out.append({"name": cf.name, "chain": None, "start": None,
                    "width": 1, "row": cf.row, "bit": cf.burn_bit,
                    "target": cf.target})
    return out


def _blocked_display(f, changed):
    """task-172 (173 HIT-4): the blocked string the picker/sheet show.
    Bundle refusals win verbatim; otherwise a feature whose column fields
    ALL ended refused (nothing left to burn) keeps an honest blocked
    string built from the per-field reasons — the sheet may never call a
    fully-refused card 'at-target'. A partly-refused feature (something
    still burns) shows no refusal headline; the refused rows themselves
    and the summary segments carry the reasons."""
    if f.blocked:
        return f.blocked
    if getattr(f, "column_refused", ()) and not changed:
        return "; ".join(f"{n}: refused — {r}" for n, r in f.column_refused)
    return ""


def _inventory_payload(ff, snap, bdf):
    """Shared /api/inventory derivation — ONE loop for both the mock and
    the hardware branch of inventory_api (addendum: pure helper
    extraction, never two copies that can drift). Maps EVERY FEATURES
    name (p2p included — an owner reversal returned the trap-13 retarget
    to the picker; the planner's own recipe guards decide whether it is
    offered on a given card) to {name,label,status,summary,defects,
    blocked,notes} with status blocked / available / at-target, and
    returns the full payload.
    Pure read of the snapshot; raises whatever the planner raises — each
    caller wraps it into the {"error": ...} channel."""
    features, specs = ff.inventory(snap)
    out = []
    for name in ff.FEATURES:
        f = features[name]
        # task-172 (173 HIT-4): refused-with-nothing-left-to-burn stays
        # 'blocked' — never 'at-target' while the rows say otherwise.
        changed = ff.has_changes(snap, f, specs)
        blocked_text = _blocked_display(f, changed)
        if f.blocked or (blocked_text and not changed):
            status = "blocked"
        elif changed:
            status = "available"
        else:
            status = "at-target"
        source = list(_FF_SOURCE.get(name, []))
        # ECC's provenance headline is the planner's own retired-recipe
        # reason (a constant lifted verbatim, never reworded).
        if name == "ecc":
            source.insert(0, ff.ECC_IFF_RETIRED_REASON)
        out.append({"name": name, "label": ff.FEATURE_NAMES[name],
                    "status": status, "summary": f.summary,
                    "defects": f.defects, "blocked": blocked_text,
                    "per_die": bool(getattr(f, "per_die", False)),
                    "notes": f.notes,
                    "pass": _FF_PASS.get(name, 2),
                    "source": source,
                    "fields": _feature_fields(ff, f, specs)})
    return {"bdf": bdf, "captured_utc": snap.captured_utc,
            "free_rows": len(snap.free_rows), "iff_start": snap.end,
            "features": out}


# ---- task 146: plain-language 'What these burns do' lede --------------
# Owner rule 2026-12-09 ('still a long read... just a few lines of what
# the burns are doing'): the FIRST thing in the report and the top of
# each feature sheet is this block — ONE short plain-language line per
# selected feature, at most _LEDE_MAX lines, grouped by burn pass (pass
# number ascending; the enforced queue order itself — columns, FF in
# ga100_ff.burn_rank order, IFF macros LAST — lives in validate_burn_queue), plus one
# fixed closing line. Every number comes from the SAME planner
# inventory summaries the plan, sheets and tables render from (the
# summary arrow 'a -> b'); nothing here re-derives a claim. These lines
# must stay jargon-free: no row/block/OTP/chain/word tokens.
_LEDE_TITLE = "What these burns do"
_LEDE_CLOSING = "Full row-by-row detail and verification below."
_LEDE_MAX = 5
_LEDE_STATIC = {
    "pcie": "data moves at the faster PCIe Gen4 speed",
    "devid": "the card reports itself as an A100 to the system",
    "nvlink": "the card links directly to other cards for shared work",
    "mig": "one card can act as several independent GPUs at once",
    "nvdec": "the card decodes video with its own built-in engine",
    "nvjpg": "the card decodes JPEG images with its own built-in engine",
    "ofa": "the card runs motion analysis with its own built-in engine",
    "ecc": "the card finds and repairs memory errors on its own",
    "sm_speed": "the card's math pipelines run at full speed",
    "opengl": "the card's OpenGL switch is set (no proven benefit on this card)",
    "vgx": "one card can serve many virtual machines at once",
    "p2p": "cards exchange data directly with each other",
    # task 182 (177 §4 lede, 185 CORRECTED WRITER TEXT): verbatim —
    # "Makes the speed override permanent so an A100 BIOS keeps full
    # speed after restart". NOT the brief's "speed unlock"/"replaced
    # BIOS" wording (185 HIT-A). Jargon-free: no row/block/OTP/chain/
    # word tokens (the task-146 lede rule).
    "ss_override": ("Makes the speed override permanent so an A100 BIOS "
                    "keeps full speed after restart"),
}


def _lede_arrow(summary):
    """The 'a -> b' number pair from a planner feature summary, or
    (None, None) when the summary carries no such pair."""
    m = re.search(r"(\d+)\s*->\s*(\d+)", str(summary or ""))
    return (int(m.group(1)), int(m.group(2))) if m else (None, None)


def _lede_per_fbp_gb(bdf):
    """This card's per-partition memory size from its OWN HBM strap
    (CFG1 readout). None whenever the identity is unavailable — the
    lede then says cannot-determine instead of quoting a GB figure."""
    try:
        return hbm_capacity(0, 0, read_cfg1(bdf) if bdf else None) \
            .get("per_fbp_gb")
    except Exception:
        return None


def _burn_lede_lines(names, summary_of, order, per_fbp_gb=None, pin=None):
    """Plain-language lines for the feature set `names`, in BURN order
    (pass grouping via _FF_PASS — pass 1 first, identity stage last —
    then the planner's FEATURES order inside a pass).
    `summary_of(name)` returns the planner's own summary string for the
    feature — the same string its sheet/table renders. Never quotes a
    number the summary does not contain.
    `pin`: a feature name whose line must lead the block (a feature
    sheet always states ITS OWN change first, task 182 C11)."""
    sel = set(names)
    out = []
    for n in sorted(sel, key=lambda x: (0 if x == pin else 1,
                                        _FF_PASS.get(x, 2),
                                        order.index(x))):
        a, b = _lede_arrow(summary_of(n))
        if n == "sms":
            if a is not None and b is not None and b > a > 0:
                out.append(f"the card computes with {b} processor groups "
                           f"instead of {a} (about "
                           f"{round((b - a) * 100 / a)}% more)")
            elif b is not None:
                out.append(f"the card computes with {b} processor groups")
            else:
                out.append("the card computes with more processor groups")
        elif n == "vram":
            if a is not None and b is not None and per_fbp_gb:
                out.append(f"more memory per card: {a * per_fbp_gb} GB -> "
                           f"{b * per_fbp_gb} GB")
            else:
                out.append("more memory per card: cannot determine the "
                           "size from this card's own data")
        elif n == "ecc":
            # task-172 (173 HIT-5): the static lede claims error
            # correction turns on — quote it only when ECC_EN actually
            # burns or is already at target; a refused ECC_EN gets the
            # honest repair-only line.
            _es = str(summary_of(n) or "")
            if "OPT_ECC_EN: refused" in _es:
                out.append("the card's memory-row repair and bad-row "
                           "marking fuses move — error correction cannot "
                           "be switched on this card")
            else:
                out.append(_LEDE_STATIC["ecc"])
        else:
            out.append(_LEDE_STATIC.get(n) or "the card gains one more "
                       "capability, listed in full below")
    if len(out) > _LEDE_MAX:
        rest = len(out) - (_LEDE_MAX - 1)
        out = out[:_LEDE_MAX - 1] + [f"plus {rest} more change(s), listed in "
                                     "the burn plan and full report."]
    return out


def _burn_lede(names, summary_of, order, per_fbp_gb=None,
               empty_line=None, pin=None):
    """The full lede block (title + lines + closing) as a payload dict.
    empty_line is the honest sentence shown when no feature is
    selected; the block is always present so readers never hunt for it."""
    lines = _burn_lede_lines(names, summary_of, order, per_fbp_gb, pin=pin)
    if not lines:
        lines = [empty_line or "nothing needs burning on this card right "
                               "now — it is already at its target"]
    return {"title": _LEDE_TITLE, "lines": lines,
            "closing": _LEDE_CLOSING}


def _ff_snapshot_from_rows(ff, raw, bdf, boot_id="mock"):
    """(snapshot, error) — build a ga100_ff Snapshot from a {index: word}
    row map through the planner's OWN offline reader (load_offline), the
    exact capture pattern ff_mock_snapshot has always used (see its
    docstring for why the boundary and Gen3 readouts are DERIVED from the
    row image, never invented). Shared by the mock plan path and the full
    report's stock-state decode — one archive construction, no drift.
    Returns (None, error) on Refusal or any read failure."""
    try:
        rows = [int(raw.get(str(i), 0), 0) if isinstance(raw.get(str(i), 0), str)
                else int(raw.get(str(i), 0))
                for i in range(ff.ROW_COUNT)]
    except Exception as e:
        return None, f"row map unreadable for decoding: {e}"
    try:
        boundary = ff.iff_boundary(rows)
        gen3 = (ff.decode(rows, boundary).get((2, 39), 0) >> ff.GEN3_BIT) & 1
        arch = {"bdf": bdf, "passes": [rows, rows],
                "rows_sha256": ff.digest_rows(rows), "boot_id": boot_id,
                "captured_utc": datetime.now(timezone.utc).isoformat(
                    timespec="seconds"),
                "snapshots": {"before": {"iff": boundary | (511 << 16),
                                         "gen3": gen3}}}
        fd, path = tempfile.mkstemp(suffix=".json", prefix="ffplan-mock-")
        try:
            with os.fdopen(fd, "w") as f:
                json.dump(arch, f)
            return ff.load_offline(path), None
        finally:
            os.unlink(path)
    except ff.Refusal as e:
        return None, str(e)
    except Exception as e:
        return None, f"{type(e).__name__}: {e}"


def ff_mock_snapshot(ff, bdf):
    """(snapshot, error) — the --mock burn-plan source. Rebuilds a
    ga100_ff.Snapshot from the mock dump's row image through the planner's
    OWN offline reader (ga100_ff.load_offline), not a new snapshot path:
    the console dump shape (rows as a {index: word} map) is written to a
    temporary two-pass archive; the IFF start register is derived from the
    PHYSICAL bit-5 boundary in the row image (never invented — the same
    value load_offline's live_iff_start check demands) and the Gen3
    readout is derived from the decoded FF array, mirroring the planner's
    own offline-derivation convention. Mock only; no BAR is ever opened.
    """
    try:
        with open(CFG["mock"]) as f:
            d = json.load(f)
    except Exception as e:
        return None, f"mock dump unreadable for planning: {e}"
    return _ff_snapshot_from_rows(ff, d.get("rows") or {}, bdf, "mock")


# ---- task 105: rowfacts — per-word sheet facts (REQUIREMENTS 3/4/5/6/7) --
# Grounding file: lane evidence 104-rowfacts.md
# ("rowfacts", 2026-12-08). Every impact/decoder/name/timeline/rival string
# below is LIFTED from rowfacts, carrying its § as a provenance comment
# (rowfacts in turn cites the shipped source file:line). value None means
# rowfacts says NOT DOCUMENTED: gui.py renders the owner-mandated honest
# fallback line, and a feature whose words have NO documented decoder line
# gets the whole DECODER section omitted (no empty shells). NEVER invent
# fuse semantics.
SHEET_IMPACT_FALLBACK = "row-level impact not documented yet"

# Word keys: "ch<chain>b<block>" (FF data word = 16-bit block payload),
# "row<n>" (native column row), "iff-header"/"iff-data" (p2p retarget).
# "recrow": the row this (chain,block) RECORD is verified-landed at
# inside the bench record 65-fresh-dump-20261127 (rowfacts §1 + this
# session's decode of rev-65-fresh-dump-20261127-163538.json).
# 113/FS11 (M15) honesty: the landed value at that row is the BENCH
# card's own per-die word, not necessarily the recipe word (blocks
# 11/12/14 land 0x1000/0x0000/0x0008 vs recipe 0x0000/0x0022/0x0000).
_FS_ROWS = {
    "sms": {  # rowfacts §2 (chain-1 floorsweep append)
        "ch1b8": {"name": "OPT_GPC_DISABLE (chain 1 block 8, bits 131-138)",
                  # GCOPY gui.py:2398 + advanced_unlocks.py:77 per rowfacts §2
                  "impact": "Turns back on the compute cores the factory "
                            "switched off, up to this card's own tested "
                            "ceiling — GPC mask = data>>3, a per-die "
                            "defect value.",
                  # task-109 correction (review 108 M2): block 8's GPC
                  # word aliases at OPT_GPC_DISABLE 0x820350
                  # (rowfacts §2 C1/O8; FIELDS["gpc"] ga100_ff.py:120).
                  # The 0x820760+4*GPC per-GPC array is the TPC alias
                  # (ga100_ff.py:143-144) — correct for blocks 11-15
                  # only. docs/CONSOLE.md:516-518.
                  "decoder": "The boot decoder replays this block's last "
                             "record into the OPT_GPC_DISABLE floorsweep "
                             "word — the live alias register is exactly "
                             "0x820350, so a cleared bit reads back as a "
                             "live unit.",
                  "clearAlias": "OPT_GPC_DISABLE (0x820350)",
                  # rev-121b P3b: this word carries MORE than GPC —
                  # name every retained field so a merged write is never
                  # a silent one.
                  "retainedBits": "kept set: OPT_NVDEC_DISABLE bits "
                                  "139-143 (ga100_ff.py:123) — owned by "
                                  "the nvdec feature; merged write "
                                  "preserves them unless the nvdec "
                                  "feature is selected (this card: bits "
                                  "11-15 stay 11111, all five nvdec "
                                  "units remain disabled, 0xFA8E -> "
                                  "0xF806)",
                  "src": _FS_BURN, "recrow": 297},
        # task-114a M12 (113 FS9): names follow THIS product's own bit
        # geometry — tpc_i starts at 187+8i, block = bit//16
        # (ga100_ff.py:143) — so block 12 carries GPC0/1/2, 13 GPC2/3/4,
        # 14 GPC4/5/6, 15 GPC6/7 + PES start (ALLSPARK 368-370, rowfacts
        # §2 agree). The catalog pair-names are kept visible as the
        # secondary reading. F6 (111): every row that can offer a 1->0
        # clear now carries the one-line replay disclosure.
        "ch1b11": {"name": "TPC GPC0 slice (chain 1 block 11, bits "
                            "187-191; catalog pair-name GPC0/1)",
                   "impact": "Turns back on the compute cores the factory "
                             "switched off, up to this card's own tested "
                             "ceiling.",
                   "decoder": "Read as the per-GPC floorsweep disable word "
                              "at 0x820760+4*GPC after the burn. A cleared "
                              "bit is boot-replay of this block's LAST "
                              "record — the OTP bits stay burned; "
                              "re-burning the block is the only 'undo'.",
                   "clearAlias": "the per-GPC word at 0x820760+4*GPC",
                   "src": _FS_BURN, "recrow": 299},
        "ch1b12": {"name": "TPC GPC0/1/2 slice (chain 1 block 12, bits "
                            "192-207; catalog name GPC1/2)",
                   "impact": "Turns back on the compute cores the factory "
                             "switched off, up to this card's own tested "
                             "ceiling.",
                   "decoder": "Read as the per-GPC floorsweep disable word "
                              "at 0x820760+4*GPC after the burn. A cleared "
                              "bit is boot-replay of this block's LAST "
                              "record — the OTP bits stay burned; "
                              "re-burning the block is the only 'undo'.",
                   "clearAlias": "the per-GPC word at 0x820760+4*GPC",
                   "src": _FS_BURN, "recrow": 300},
        "ch1b13": {"name": "TPC GPC2/3/4 slice (chain 1 block 13, bits "
                            "208-223; catalog name GPC2/3) — not "
                            "enumerated in the ALLSPARK reference "
                            "stream; planner-derived per the Part-4a "
                            "per-die rule — UNTESTED: enables bits "
                            "219-223 = GPC4 TPC0-4 (5 TPCs on this card, "
                            "previously fully disabled — current word "
                            "0xF800); the VALUE is this card's planner "
                            "output and has no landing in any master "
                            "stream (the 65-record at row 301 is the "
                            "BENCH card's own per-die word — 113/FS11 "
                            "M15 note)",
                   "impact": "Turns back on the compute cores the factory "
                             "switched off, up to this card's own tested "
                             "ceiling.",
                   "decoder": "Read as the per-GPC floorsweep disable word "
                              "at 0x820760+4*GPC after the burn. A cleared "
                              "bit is boot-replay of this block's LAST "
                              "record — the OTP bits stay burned; "
                              "re-burning the block is the only 'undo'.",
                   "clearAlias": "the per-GPC word at 0x820760+4*GPC",
                   # rev-121b P3a: the sheet's own name already says
                   # planner-derived — the source must agree. recrow 301
                   # STAYS: the RECORD's bench landing is bench-verified;
                   # the VALUE is not.
                   "src": _FS_PLAN, "recrow": 301},
        "ch1b14": {"name": "TPC GPC4/5/6 slice (chain 1 block 14, bits "
                            "224-239; catalog name GPC3/4)",
                   "impact": "Turns back on the compute cores the factory "
                             "switched off, up to this card's own tested "
                             "ceiling.",
                   "decoder": "Read as the per-GPC floorsweep disable word "
                              "at 0x820760+4*GPC after the burn. A cleared "
                              "bit is boot-replay of this block's LAST "
                              "record — the OTP bits stay burned; "
                              "re-burning the block is the only 'undo'.",
                   "clearAlias": "the per-GPC word at 0x820760+4*GPC",
                   "src": _FS_BURN, "recrow": 302},
        "ch1b15": {"name": "TPC GPC6/7 + OPT_PES_DISABLE start (chain 1 "
                            "block 15, bits 240-255; catalog name GPC4/5)",
                   # rowfacts §2: PES bits source rule docs/CONSOLE.md:767-776
                   "impact": "Turns back on the compute cores the factory "
                             "switched off — the PES bits come from this "
                             "card's own PES defect readout.",
                   "decoder": "Read as the per-GPC floorsweep disable word "
                              "at 0x820760+4*GPC after the burn. A cleared "
                              "bit is boot-replay of this block's LAST "
                              "record — the OTP bits stay burned; "
                              "re-burning the block is the only 'undo'.",
                   "clearAlias": "the per-GPC word at 0x820760+4*GPC",
                   "src": _FS_BURN, "recrow": 303},
        "ch1b16": {"name": "OPT_PES_DISABLE (chain 1 block 16, "
                           "bits 256-271)",
                   "impact": "Turns back on the compute cores the factory "
                             "switched off — PES bits are per-die.",
                   "decoder": "Read with the GPC/TPC closure: a GPC that "
                              "holds a defective PES unit stays off. A "
                              "cleared bit is boot-replay of this block's "
                              "LAST record — the OTP bits stay burned; "
                              "re-burning the block is the only 'undo'.",
                   "clearAlias": "the GPC/TPC/PES closure",
                   "src": _FS_BURN, "recrow": 304},
        "ch1b17": {"name": "PES upper bits 272-274 (chain 1 block 17)",
                   "impact": "Turns back on the compute cores the factory "
                             "switched off — PES bits are per-die.",
                   "decoder": "Read with the GPC/TPC closure alongside "
                              "block 16's PES bits. A cleared bit is "
                              "boot-replay of this block's LAST record — "
                              "the OTP bits stay burned; re-burning the "
                              "block is the only 'undo'.",
                   "clearAlias": "the GPC/TPC/PES closure",
                   "src": _FS_BURN},  # no 65-record row: GPU1-only burn
                                      # (rowfacts §2 WHY-WINNING)
        # task-114a C2 (113): blocks 24/25/28 are RECONFIG words the
        # ALLSPARK reference stream never enumerates — named per FIELDS
        # (reconfig0/1/2/7, ga100_ff.py:144-149), impact kept honestly
        # blank, plan-alignment status stated.
        "ch1b24": {"name": "RECONFIG GPC0 slice (chain 1 block 24, bits "
                            "392-399) — not enumerated in the ALLSPARK "
                            "reference stream (planner RECONFIG word "
                            "class; ALLSPARK:373 documents the class via "
                            "block 26)",
                   "impact": None, "decoder": None,
                   "src": _FS_BURN},
        "ch1b25": {"name": "RECONFIG GPC1/2 slice (chain 1 block 25, bits "
                            "400-415) — same plan-alignment status as "
                            "block 24 (not in the ALLSPARK stream)",
                   "impact": None, "decoder": None,
                   "src": _FS_BURN},
        # task-114b F5 (111 fix #1): block 26 is ALLSPARK-documented —
        # the reference stream burns C1/O26 (ALLSPARK.md:373) — so it
        # KEEPS its place in the recommended class with its real impact
        # text, not the honest fallback. Block 27 below stays disputed.
        "ch1b26": {"name": "GPC3+GPC4 RECONFIG (chain 1 block 26, bits "
                           "416-431)",
                   "impact": "Releases the GPC3/GPC4 RECONFIG disables — "
                             "ALLSPARK Part 4 burns this word as 'GPC3+"
                             "GPC4 RECONFIG -> 0 (SM 104 -> 108)' "
                             "(ALLSPARK.md:373); the planner maps these "
                             "bits to reconfig3/reconfig4 "
                             "(ga100_ff.py:144-149).",
                   "decoder": "Counts into the SM ceiling with the TPC "
                              "masks (reconfig | tpc, ga100_ff.py:581).",
                   "clearAlias": "per the ALLSPARK last-write-wins rule "
                                 "(ALLSPARK.md:373)",
                   "src": _FS_BURN, "recrow": 308},
        # task-114a F5 text part (111): block 27 is NOT an ALLSPARK sms
        # step — the note must read as an explicit acknowledgement, not
        # silently-recommended copy. C2: extra vs plan, plan-alignment
        # status stated in-line.
        "ch1b27": {"name": "chain 1 block 27 (bits 432-447) — carries "
                           "reconfig5/reconfig6 (ga100_ff.py:148-149). "
                           "This card's queued record clears exactly ONE "
                           "bit: global 432 = reconfig5 bit 0 = GPC5 TPC0 "
                           "— grounded in the inventory note 'RECONFIG "
                           "restrictions to clear: GPC3 TPCs: 0; GPC5 "
                           "TPCs: 0.' with TPC_DEFECTIVE_GPC5=0x0 (GPC5 "
                           "is defect-free on this card); ~2 SM gain "
                           "(one TPC, 2 SM per TPC, sm_count "
                           "ga100_ff.py:581). Still NOT in the ALLSPARK "
                           "reference stream and the word's field meaning "
                           "is undocumented (task-114b): the 121 audit's "
                           "drop-to-expert-opt-in ('reconfig-b27') is "
                           "DEFERRED pending the owner's word "
                           "(unimplemented at e856294 — inventory sets "
                           "reconfig targets unconditionally, "
                           "ga100_ff.py:575), so the row stays queued "
                           "carrying this record instead of the old "
                           "disclaimer; any cleared bit is boot-replay of "
                           "this block's LAST record (OTP bits stay "
                           "burned)",
                   # task-128 W2: the ROW lines must agree with the
                   # feature-level copy above — planner-derived source
                   # (block 13's treatment mirrored, rev-121b P3a)
                   # and the record-grounded GPC5 TPC0 impact the name
                   # already states; recrow 309 STAYS (the bench
                   # landing is record-verified; the VALUE is derived).
                   "impact": "GPC5 TPC0 reconfig, +~2 SM (one TPC, "
                             "2 SM per TPC, sm_count ga100_ff.py:581) "
                             "— defect readout TPC_DEFECTIVE_GPC5=0 "
                             "(derived from this card's live defect "
                             "words).",
                   "decoder": "Read as reconfig5 bit 0 (global 432) in "
                              "the reconfig | tpc SM-count sum "
                              "(ga100_ff.py:581); a cleared bit is "
                              "boot-replay of this block's LAST record "
                              "— the OTP bits stay burned.",
                   "disputed": True,
                   "src": _FS_PLAN_DEFECT, "recrow": 309},
        "ch1b28": {"name": "RECONFIG GPC7 slice (chain 1 block 28, bits "
                            "448-455) — same plan-alignment status as "
                            "block 24 (not in the ALLSPARK stream)",
                   "impact": None, "decoder": None,
                   "src": _FS_BURN},
    },
    "vram": {  # rowfacts §3 (chain-1 memory floorsweep append)
        "ch1b5": {"name": "OPT_FBIO_DISABLE (chain 1 block 5, bits 83-95)",
                  # GCOPY gui.py:2399 + ga100_ff.py:624 via rowfacts §3
                  "impact": "Re-enables HBM partitions the factory "
                            "disabled — partition unlock only; usable GiB "
                            "depends on populated HBM, geometry and memory "
                            "tests.",
                  # rowfacts §3 DECODER (FIELDS ga100_ff.py:118)
                  "decoder": "The FBIO defect readout alias 0x8205D4 "
                             "exposes this mask at every boot after the "
                             "burn. A cleared bit is boot-replay of this "
                             "block's LAST record — the OTP bits stay "
                             "burned; re-burning the block is the only "
                             "'undo'.",
                  "src": _FS_BURN, "recrow": 294},
        "ch1b6": {"name": "FBIO+FBPA merged (chain 1 block 6, bits 96-111)",
                  "impact": "Re-enables HBM partitions the factory "
                            "disabled — one merged record covers both "
                            "fields.",
                  # rowfacts §3 (advanced_unlocks.py:74-75, rev-46)
                  "decoder": "The decoder takes one merged record: "
                             "last-wins is per block (historic trap: two "
                             "traps misread this). A cleared bit is boot-replay of this "
                             "block's LAST record — the OTP bits stay "
                             "burned; re-burning the block is the only "
                             "'undo'.",
                  "src": _FS_BURN, "recrow": 295},
        "ch1b7": {"name": "OPT_FBPA_DISABLE (chain 1 block 7, "
                          "bits 112-127)",
                  "impact": "Re-enables HBM subpartitions the factory "
                            "disabled.",
                  "decoder": "The FBPA defect readout alias 0x8205D0 "
                             "exposes this mask at every boot. A cleared "
                             "bit is boot-replay of this block's LAST "
                             "record — the OTP bits stay burned; "
                             "re-burning the block is the only 'undo'.",
                  "src": _FS_BURN, "recrow": 296},
        # task-114a M10 (113 FS7): FIELDS["rop"] starts at global bit
        # 319 = block-19 payload bit 15, so this word also carries the
        # first ROP_L2 bit — named for both fields as the authority does
        # (advanced_unlocks.py:90-91).
        "ch1b19": {"name": "OPT_FBP_DISABLE + OPT_ROP_L2 first bit 319 "
                           "(chain 1 block 19, bits 307-319)",
                   "impact": "Re-enables whole HBM partitions the factory "
                             "disabled.",
                   # rowfacts §3 (advanced_unlocks.py:90-91)
                   "decoder": "FBP mask = data>>3 in the boot replay "
                              "(rev-46, /53). A cleared bit is "
                              "boot-replay of this block's LAST record — "
                              "the OTP bits stay burned; re-burning the "
                              "block is the only 'undo'.",
                   "src": _FS_BURN, "recrow": 305},
        "ch1b20": {"name": "OPT_ROP_L2_DISABLE (chain 1 block 20, "
                           "bits 320-335)",
                   "impact": "Re-enables the ROP/L2 slices the defect "
                             "closure keeps with their partitions.",
                   "decoder": None,  # rowfacts §3 lists no decoder line
                                     # for block 20
                   "src": _FS_BURN, "recrow": 306},
        # task-114b L1 (113 FS8, M11): the two field-span spill words the
        # vram recipe also touches ARE identifiable from FIELDS
        # (fbpa 107-130, rop 319-342 — ga100_ff.py:119/127) — named, with
        # impact honestly blank (no invented semantics).
        "ch1b8": {"name": "FBPA bits 128-130 (chain 1 block 8, shared "
                          "word with GPC_DISABLE)",
                  "impact": None, "decoder": None,
                  "src": _FS_BURN},
        "ch1b21": {"name": "ROP/L2 bits 336-342 (chain 1 block 21)",
                   "impact": None, "decoder": None,
                   "src": _FS_BURN},
    },
    "nvlink": {  # rowfacts §4
        "ch1b23": {"name": "OPT_NVLINK_DISABLE (chain 1 block 23, "
                           "bits 368-370)",
                   # GCOPY gui.py:2400 + ga100_ff.py:630 via rowfacts §4
                   "impact": "Frees the fuse that keeps the NVLink ports "
                             "off — working NVLink also requires "
                             "board/bridge and firmware setup.",
                   # rowfacts §4 DECODER (REGISTERS ga100_ff.py:167)
                   "decoder": "The shared block-23 word replays last-wins; "
                              "CP-disabled groups stay readable at "
                              "0x820688. A cleared bit is boot-replay of "
                              "this block's LAST record — the OTP bits "
                              "stay burned; re-burning the block is the "
                              "only 'undo'.",
                   "src": _FS_BURN, "recrow": 307},
    },
    "pcie": {  # rowfacts §5 (chain-2 append; ALLSPARK §Part-4 rows 304-306)
        "ch2b39": {"name": "Gen3 restriction (chain 2 block 39, "
                           "payload bit 9)",
                   # GCOPY gui.py:2401 + ga100_ff.py:637 via rowfacts §5
                   "impact": "Lifts the factory Gen3 link-speed cap so the "
                             "card can run at Gen3/Gen4 — it does not "
                             "repair lanes or train the link.",
                   # rowfacts §5 DECODER (ga100_ff.py:633-634)
                   "decoder": "The live gen3 readout 0x820250 must equal "
                              "block 39 bit 9 after the burn — FF/live "
                              "agreement is enforced or the planner "
                              "refuses. A cleared bit is boot-replay of "
                              "this block's LAST record — the OTP bits "
                              "stay burned; re-burning the block is the "
                              "only 'undo'.",
                   "src": _FS_BURN, "recrow": 310},
        "ch2b47": {"name": "PCIE_MAGIC_BITS_D GEN4_SPEED_DISABLE "
                           "(chain 2 block 47 bit 3 = MAGIC_D bit 25)",
                   # advanced_unlocks.py:129-133 via rowfacts §5
                   "impact": "Clears the Gen4 speed cap — REQUIRED for "
                             "Gen4 on this fleet: the tested cards reach "
                             "Gen4 only with these burned (a riser swap "
                             "alone is not enough).",
                   # rowfacts §5 (pass-3 derivation, rev-54 §3)
                   "decoder": "Block 47 bit 3 = MAGIC_D bit 25 "
                              "GEN4_SPEED_DISABLE — the CMPGlitch pass-3 "
                              "derivation confirmed 0x0059 -> 0x0051. A "
                              "cleared bit is boot-replay of this block's "
                              "LAST record — the OTP bits stay burned; "
                              "re-burning the block is the only 'undo'.",
                   "src": _FS_BURN, "recrow": 311},
        "ch2b49": {"name": "OPT_PCIE_BOOT_GEN23/GEN3 boot policy "
                           "(chain 2 block 49, bits 6/7)",
                   # ALLSPARK §Part-4 row 306 via rowfacts §5
                   "impact": "Clears the boot Gen2/3 and boot Gen3 "
                             "disables so the boot firmware no longer "
                             "latches a lower link cap.",
                   "decoder": None,  # rowfacts §5: NOT DOCUMENTED —
                                     # bit-level mapping unresolved
                   "src": _FS_BURN, "recrow": 312},
    },
    "sm_speed": {  # rowfacts §6; source is the guide — no dated record for
                   # the native speed_select clear (NOT DOCUMENTED timeline)
        "ch2b78": {"name": "speed_select C2/O78 (chain 2 block 78, "
                           "bits 1248-1263)",
                   # GCOPY gui.py:2402 + ALLSPARK §Part-4 row 308
                   "impact": "Clears the FP/SM speed throttle (FFMA/FMLA/"
                             "IMLA selectors) so core math runs at native "
                             "rate.",
                   # rowfacts §6 DECODER (SPEED_REGISTERS ga100_ff.py:53-55)
                   "decoder": "The eight selector readouts 0x82059C, "
                              "0x8207D4, 0x8207D8 and 0x8207DC+4i must "
                              "equal the packed FF field after the burn — "
                              "a mismatch refuses the feature.",
                   "src": _FS_SPARK4},
        "ch2b79": {"name": "speed_select O79[7:0] (chain 2 block 79) — "
                           "O79[15:8] preserved",
                   # ALLSPARK §Part-4 row 324 (IMLA2/3/4 selects);
                   # task-114a M14 (113 FS10): the row's target is a
                   # CLEAR to selector 0 (full rate), not a "set".
                   "impact": "Clears the remaining int8 speed selectors to "
                             "full rate while preserving O79[15:8] "
                             "(reference stream row 324 burns 0x2e00 — "
                             "upper byte preserved, low byte zero).",
                   "decoder": "Same eight-selector agreement check as "
                              "C2/O78 after the burn.",
                   "src": _FS_SPARK4},
        "row6": {"name": "OPT_SM_SPEED_SELECT_DP_CONTROL (rows 6/7, "
                         "data bit 26 / undo bit 27)",
                   # ALLSPARK §Part-4 column table "FP64 full rate";
                   # task-114a M06 (113 FS5 text part): the summary is
                   # computed per card (planner emits nothing when the
                   # column already holds the target) — the row copy
                   # must state that condition instead of asserting a
                   # pending burn.
                   "impact": "FP64 full rate: the column undo bit "
                             "switches double-precision math to full "
                             "rate — where this card's column already "
                             "holds the target the planner emits no "
                             "burn and the row shows no bits moving.",
                   # rowfacts §6 (ga100_ff.py:672)
                   "decoder": "Rows 6/7 bit 27 undo = the FP64 speed "
                              "select the boot decode reads.",
                   "src": _FS_SPARK4},
        "row7": {"name": "(redundant copy of row 6)",
                 "impact": "Redundant physical copy — burns together "
                           "with row 6.",
                 "decoder": None,
                 "src": _FS_SPARK4},
    },
    "mig": {  # rowfacts §7
        "ch1b23": {"name": "OPT_SYS_PIPE_DISABLE (chain 1 block 23, "
                           "bits 372-379)",
                   # GCOPY gui.py:2403 + ga100_ff.py:677-678
                   "impact": "Frees the hardware pipes MIG partitions run "
                             "on — MIG mode/profiles still need "
                             "compatible driver/firmware setup.",
                   # rowfacts §7 DECODER (FIELDS :130; CP_REGISTERS :172-173)
                   "decoder": "The shared block-23 word replays last-wins "
                              "(with NVLink and OFA); the sys_pipe readout "
                              "0x8203A4 and CP 0x8203A8 expose the pipes. "
                              "A cleared bit is boot-replay of this "
                              "block's LAST record — the OTP bits stay "
                              "burned; re-burning the block is the only "
                              "'undo'.",
                   "src": _FS_BURN, "recrow": 307},
    },
    "nvdec": {  # rowfacts §8 — decoder NOT DOCUMENTED (reconstructed layout)
        # task-114a DRIFT leads (112 fix 4): nvdec/nvjpg/ofa live in the
        # RECONSTRUCTED TOP_FS layout (ga100_ff.py:121-124) and the
        # planner's own feature note says "saved-readout/layout checks
        # passed, hardware unlock unverified" (ga100_ff.py:695) — the
        # sheet copy must carry that caveat wherever the unlock reads.
        "ch1b8": {"name": "nvdec disable bits 139-143 (chain 1 block 8)",
                  # GCOPY gui.py:2404 + ga100_ff.py:679-680
                  "impact": "Frees the dedicated video-decoder engines — "
                            "layout reconstructed, hardware unlock "
                            "unverified; working decode still needs "
                            "firmware and userspace video support.",
                  "decoder": None,  # rowfacts §8 + COVERAGE MATRIX: decoder NO
                  "src": _FS_BURN, "recrow": 297},
    },
    "nvjpg": {  # rowfacts §9 — decoder NOT DOCUMENTED
        "ch1b9": {"name": "nvjpg disable bit 146 (chain 1 block 9)",
                  # task-114a DRIFT lead: reconstructed layout, unverified.
                  "impact": "Frees the dedicated JPEG decoder — layout "
                            "reconstructed, hardware unlock unverified; "
                            "application/library support is still "
                            "required.",
                  "decoder": None,
                  "src": _FS_BURN, "recrow": 298},
    },
    "ofa": {  # rowfacts §10 — decoder NOT DOCUMENTED
        "ch1b23": {"name": "ofa disable bit 371 (chain 1 block 23)",
                   # task-114a DRIFT lead: reconstructed layout, unverified.
                   "impact": "Frees the optical-flow accelerator — layout "
                             "reconstructed, hardware unlock unverified; "
                             "application/driver support is still "
                             "required.",
                   "decoder": None,
                   "src": _FS_BURN, "recrow": 307},
    },
    "ecc": {  # rowfacts §11 (native column OTP; ALLSPARK §Part-4 column table)
        "row2": {"name": "OPT_SM_TTU_EN_CONTROL (register 0x820168, "
                         "data bit 20 — burns undo bit 21)",
                 # ga100_ff.py:390 via rowfacts §11; task-114a M07
                 # (113 FS5 text part): conditional like the planner —
                 # an already-at-target column burns nothing.
                 "impact": "Turns on post-ECO poison: SM_TTU's one-time "
                           "undo flips the inverted global poison-disable "
                           "— where this card's column already holds the "
                           "target the planner emits no burn and the row "
                           "shows no bits moving.",
                 # rowfacts §11 DECODER (ga100_ff.py:60-61, 316, 298-299)
                 "decoder": "Post-ECO GA100 decodes SM_TTU inverted: "
                            "OPT_SM_TTU_EN=0 enables post-ECO poison; "
                            "requires subrevision >= 1.",
                 "src": _FS_ANY_TTU},
        "row3": {"name": "(redundant copy of row 2)",
                 "impact": "Redundant physical copy — burns together with "
                           "row 2.",
                 "decoder": None, "src": _FS_ANY_TTU},
        "row6": {"name": "OPT_ECC_EN (register 0x820228, data bit 28)",
                 # GCOPY gui.py:2407 + ALLSPARK §Part-4 column table
                 "impact": "Turns on error-correcting memory data at the "
                           "permanent (column-fuse) level. (Capacity note: "
                           "ALLSPARK attributes \"keeps full capacity\" to "
                           "the per-boot sideband ECC mechanism, not this "
                           "fuse level — §Part-6.)",
                 # rowfacts §11 (dev_fuse.h aliases ga100_ff.py:84-85)
                 "decoder": "Decoded as NV_FUSE_OPT_ECC_EN — the guide's "
                            "column table shows the 0x86500003 -> "
                            "0x96500003 shape at rows 6/7 bit 28.",
                 "src": _FS_ANY_ECC},
        "row7": {"name": "(redundant copy of row 6)",
                 "impact": "Redundant physical copy — burns together with "
                           "row 6.",
                 "decoder": None, "src": _FS_ANY_ECC},
        "row48": {"name": "OPT_ROW_REMAPPER_EN (register 0x82102C, bit 5)",
                  # GCOPY "row repair at the permanent level"; task-114a
                  # M08 (113 FS5 text part): a primary/redundant copy
                  # mismatch is a REFUSED row (ga100_ff.py:361-363),
                  # never a completed burn and never "already at
                  # target".
                  "impact": "Enables row repair at the permanent "
                            "(column-fuse) level. Where the primary and "
                            "redundant copies disagree this is a partial "
                            "burn the planner refuses — no repair is "
                            "programmed and the row is not 'at target'.",
                  "decoder": "Decoded as NV_FUSE_OPT_ROW_REMAPPER_EN at "
                             "rows 48/49 bit 5.",
                  "src": _FS_ANY_REMAP},
        "row49": {"name": "(redundant copy of row 48)",
                  "impact": "Redundant physical copy — burns together "
                            "with row 48; on a copy mismatch the planner "
                            "refuses both rows.",
                  "decoder": None, "src": _FS_ANY_REMAP},
    },
    "opengl": {  # rowfacts §12 — decoder NOT DOCUMENTED (alias name only)
        "row6": {"name": "OPT_OPENGL_EN (register 0x820200, data bit 18)",
                 "impact": "Sets the permanent OpenGL-enable column.",
                 "decoder": None, "src": _FS_SPARK4},
        "row7": {"name": "(redundant copy of row 6)",
                 "impact": "Redundant physical copy — burns together with "
                           "row 6.",
                 "decoder": None, "src": _FS_SPARK4},
    },
    "vgx": {  # rowfacts §13 — decoder NOT DOCUMENTED (alias name only)
        "row22": {"name": "OPT_VGX_EN (register 0x820510, data bit 19)",
                  "impact": "Sets the permanent virtualization (VGX) "
                            "column used by vGPU software.",
                  "decoder": None, "src": _FS_SPARK4},
        "row23": {"name": "(redundant copy of row 22)",
                  "impact": "Redundant physical copy — burns together "
                            "with row 22.",
                  "decoder": None, "src": _FS_SPARK4},
    },
    "p2p": {  # rowfacts §14 (IFF retarget; ALLSPARK §Part-4 NV_P2P para)
        "iff-header": {"name": "trap-13 WRITE_DW header: TRAP13_ACTION -> "
                               "P2P_PLM (NV_P2P_PRIV_LEVEL_MASK)",
                       # ga100_ff.py:536/539 via rowfacts §14
                       "impact": "Retargets the factory trap-13 action "
                                 "row so P2P privileges come fully on at "
                                 "every reset; FORCE_ERROR_RETURN is "
                                 "removed while the MATCH, MASK and "
                                 "MATCH_CFG writes are preserved.",
                       # rowfacts §14 DECODER (ga100_ff.py:749-750)
                       "decoder": "The retargeted header re-points the "
                                  "trap-13 action at "
                                  "NV_P2P_PRIV_LEVEL_MASK; strict "
                                  "bit-addition is enforced on the patch.",
                       "src": _FS_SPARK4},
        "iff-data": {"name": "data operand: 8 = FORCE_ERROR_RETURN -> "
                             "0xFFFFFFFF",
                     # ALLSPARK §Part-4 "opens the NV_P2P privilege mask
                     # at every reset"
                     "impact": "Opens the NV_P2P privilege mask with a "
                               "reset value of 0xffffffff.",
                     # rowfacts §14 (ga100_ff.py:864-868, 541)
                     "decoder": "Plan-level replay must then read "
                                "P2P_PLM=0xffffffff — boot replay and "
                                "functional peer access still require "
                                "hardware validation.",
                     "src": _FS_SPARK4},
    },
    "devid": {  # rowfacts §15 appendix A (identity; guide §Part-4 DEVID para)
        "ch2b37": {"name": "DEVIDA (chain 2 block 37)",
                   "impact": "Sets the identity the driver reads to A100 "
                             "PCIe 80GB (10de:20b5) — the effect lands "
                             "only at a cold boot.",
                   "decoder": None, "src": _FS_SPARK4},
        "ch2b38": {"name": "DEVIDB (chain 2 block 38)",
                   # ALLSPARK §Part-4 "DEVID A and B" — task-172 G1
                   # (173 HIT-6): the GRID/vGPU condition and the
                   # must-match rule in one short sentence (task 205:
                   # timing flexible — burn with Pass 1 before flashing
                   # recommended, or a separate final pass after the
                   # flash); the SR-IOV / virtual-function jargon is
                   # dropped (owner copy doctrine).
                   "impact": "Sets the chip identity GRID-driver vGPU "
                             "software needs — DEVIDB must match the "
                             "A100 VBIOS it runs: burn it with Pass 1 "
                             "before flashing (recommended) or as a "
                             "separate final pass after the flash.",
                   "decoder": None, "src": _FS_SPARK4},
    },
}

# TIMELINE (requirement 7): the winning record's full KNOWN timeline,
# origin -> validation -> selection, grounded ONLY in record metadata
# (rowfacts COVERAGE MATRIX timeline column: advanced_unlocks.py:103-121 dates
# "Nov-18 dumps" / sn-SERIAL-C/20261124-112031 / GEN4 ruling 2026-11-25,
# and the dated 65-fresh-dump-20261127 record). Serials are the masked
# forms rowfacts carries.
_FS_TL_CORE = [
    "Origin: the pre-burn Nov-18 2026 dumps of the tested cards behind "
    "the signed burn plans.",
    "Validation: the post-burn card read-back dump 20261124-112031 "
    "confirmed the words landed byte for byte.",
    "Selection: carried into the golden recipe and re-confirmed on the "
    "dated bench record 65-fresh-dump-20261127 (dump started "
    "2026-11-27T16:35:38).",
    # task-114a F4 text part (111): row numbers are per-card, so a
    # receipt count shown for these rows must never read as this card's
    # own history. The live counts stay derived in the sheet's receipts
    # line; this states the counting rule.
    # task-128 W3: both numbers are LABELLED with their scope — the
    # bench-wide figure is counted BY ROW NUMBER ALONE at the rows this
    # sheet lists (so it moves when the planned rows move, not only on
    # new burns — the 48->54 scenario, rev-128), the own figure is
    # the chip-scoped one (serial/chip-ID attributed).
    "Receipts: any burn-receipt count shown at these row numbers is "
    "N receipts across bench records (row addresses are per-card — "
    "other cards' burns share the numbering, and N is counted BY ROW "
    "NUMBER ALONE, so it moves when the planned row list moves, not "
    "only when new burns happen); this card's own receipts are "
    "counted separately as X at its own rows — X is the chip-scoped "
    "figure (serial/chip-ID attributed) and changes only when THIS "
    "card burns.",
]
_FS_TL_NONE = ("No dated bench record exists for these words yet — the "
               "pass order above is the only timeline this sheet can "
               "honestly show.")
_FS_TIMELINE = {
    "sms": _FS_TL_CORE, "vram": _FS_TL_CORE, "nvlink": _FS_TL_CORE,
    "mig": _FS_TL_CORE, "nvdec": _FS_TL_CORE, "nvjpg": _FS_TL_CORE,
    "ofa": _FS_TL_CORE,
    "pcie": _FS_TL_CORE + [
        "Selection ruling: the 2026-11-25 operator ruling — chain-2 "
        "blocks 39/47/49 are required for Gen4 on this fleet (a riser "
        "swap alone does not do it)."],
    "ecc": [
        "Origin: the legacy ECC shadow (IFF) recipe tested before "
        "2026-11-15.",
        "Validation: the verified c2 cold-boot trial of 2026-11-15 left "
        "ECC and poison disabled — that result retired the shadow "
        "recipe.",
        "Selection: the native column writes — 'column programming and "
        "cold-boot enables verified on c2'.",
        # task-114a M09 (113 FS6 text part); task-161 re-quote: the planner's
        # note "Error-correction and bad-row repair are enabled" (plain at
        # source since 161, lives in ga100_ff) is a static recipe line — the
        # sheet surfaces the derived reading next to it.
        "The planner note 'Error-correction and bad-row repair are enabled' is a "
        "static recipe line: per card it is derived — columns already "
        "at target are skipped and mismatched primary/redundant copies "
        "are refused, exactly as this sheet's rows and summary show."],
    # task-114a M13 (113) text part: p2p's recipe prose can render while
    # the feature is blocked and its table is empty — say so honestly.
    "p2p": [
        _FS_TL_NONE,
        "Row visibility: this feature's rows render only once the "
        "factory trap-13 WRITE_DW is found in the card's IFF window — "
        "while it is blocked the table stays empty and the card shows "
        "the retarget the recipe would perform, not a burn set."],
    # sm_speed / opengl / vgx: COVERAGE MATRIX timeline NO -> honest line
}

# RIVALS (requirement 7): rival-vs-winner lines for features that HAVE
# rival records, grounded in record metadata only (rowfacts COVERAGE MATRIX rivalry
# column + the signed-recipe other_data variants). Features with no
# rivalry documented get NO line at all — nothing is asserted either way.
_FS_RIVALS = {
    "sms": [
        # task-114a (110 A4 + 113 FS1/FS2, C3): NO per-shown-card hex.
        # The rival values are named as the record PAIRS they are —
        # first value = winner card (advanced_unlocks.py data), second
        # = the other tested card's other_data (AU:77-89). This card's
        # own targets are only ever the recomputed table values.
        "Rival records exist per die on the signed recipe: the two "
        "tested cards burned different words at the same blocks — block "
        "8 0x0006 vs 0x0016, block 12 0x0022 vs 0x07F8, block 15 0x0000 "
        "vs 0xC080, block 16 0x0000 vs 0x0001 — the first value at each "
        "block is the winner card's word (its block-8 landing is "
        "verified at row 297 of 65-fresh-dump-20261127) and the second "
        "value is the other tested card's other_data in the signed "
        "recipe. No listed word is copied to your card: the planner "
        "recomputes blocks 8/11-17 from the SHOWN card's own defect "
        "readouts and the End state above shows those recomputed values "
        "— a zero-defect card burns 0x0000 at 12/15/16.",
        "Why this wins: every value is recomputed from THIS card's own "
        "defect readouts — a per-die defect value, never record "
        "popularity. Block 17 appears in this class's recipe set and "
        "burns only where this card's PES defect word demands it; where "
        "nothing moves the table shows no bits moving."],
    "vram": ["No per-die rivalry documented on these blocks — both "
             "tested cards carry identical words."],
    # task-114a M04 (113 FS3 / 112 fix 2): attribution follows
    # advanced_unlocks.py:93-94 — data 0x0000 is the WINNER card's word
    # (landed at row 307 of 65-fresh-dump-20261127), other_data 0x0800
    # is the OTHER tested card's burn. bb2a120 had this inverted.
    "nvlink": ["Rival record values on the shared block 23: the winner "
               "0x0000 (the signed recipe's word, landed at row 307 of "
               "65-fresh-dump-20261127) vs 0x0800 burned on the other "
               "tested card (other_data) — this card's word is "
               "recomputed as its own defect | CP-disabled closure."],
    # task-114a M05 (113 FS4 / 112 fix 3): the pipe-7 mask belongs to
    # the card that burned 0x0800 (rowfacts §7 scopes it to d39, defect
    # 0x80) — never asserted for the shown card.
    "mig": ["Same record rivalry as NVLink on block 23: winner 0x0000 "
            "vs the other tested card's 0x0800 (other_data) — that "
            "0x0800 is the card whose readout kept pipe 7 masked; this "
            "card masks whatever its own SYS_PIPE defect/CP readouts "
            "report."],
    "nvdec": ["Single record — no rivalry documented for these bits "
              "(the block-8 per-die diffs are GPC-attributed)."],
    "nvjpg": ["Single record — no rivalry documented (burned 0x0000 on "
              "all tested cards)."],
    "ofa": ["Single record — no rivalry documented for the ofa bit "
            "itself."],
    "pcie": [
        "Rival attribution on block 39: the tested-plan note left bit 1 "
        "vs bit 9 ambiguous (its data 0x0582 sets bit 1) — the "
        "confirmed bit-9 mapping wins because the live 0x820250 readout "
        "must equal block 39 bit 9 or the planner refuses.",
        "Block 47's winner stands on the pass-3 derivation "
        "(0x0059 -> 0x0051, verified landed)."],
    "sm_speed": [
        # task 182 G4 (177 §2): the old refusal story is false now — the
        # SS0/SS1 macros are a separate proposal (ss_override), not a
        # refused rival. The two mechanisms are independent and both may
        # be selected (ga100_ff's native-rate check excludes SS0/SS1 by
        # address; 180 §2 guard audit).
        "Rival mechanism: the SS0/SS1 boot-instruction macros (rows "
        "484-487, burned on 4 bench cards) are a separate proposal — the "
        "'Compute override (permanent)' feature. The native speed_select "
        "+ DP-column clear stays the sm_speed path; the two mechanisms "
        "are independent and both may be selected."],
    "ecc": [
        "Documented winner: the legacy ECC IFF shadow recipe was "
        "retired after the verified 2026-11-15 c2 cold-boot trial left "
        "ECC and poison disabled; the native column writes won "
        "('column programming and cold-boot enables verified on c2')."],
    # opengl / vgx / p2p: COVERAGE MATRIX rivalry NO -> no rival line at all
}


def _fs105_bits(before, after, width):
    """Plain-English bit movement inside one word (requirements 3/4):
    cleared/set bit positions of a `width`-bit payload, as data only."""
    m = (1 << width) - 1
    before &= m
    after &= m
    cleared = sorted(i for i in range(width) if (before >> i) & 1
                     and not (after >> i) & 1)
    setb = sorted(i for i in range(width) if (after >> i) & 1
                  and not (before >> i) & 1)
    parts = []
    if cleared:
        parts.append("bits cleared " + ",".join(str(i) for i in cleared))
    if setb:
        parts.append("bits set " + ",".join(str(i) for i in setb))
    return "; ".join(parts) if parts else \
        "no bits move on this card — already at target"


def _fs105_row(key, ent, kind, label, before, after, width, src_default,
               row_no=None):
    """One ROW-table entry with rowfacts impact/decoder/source and the
    honest fallback wherever rowfacts says NOT DOCUMENTED.

    task-114b row-dict keys (111 F2/F5/F6 fix specs):
    - "zeroDelta": this card's current == target — the render side badges
      the row ("no-op for this card") instead of letting it read as a
      burn. The planner never burns such words at all (the change filter
      at ga100_ff.py:820, mirrored for column fields at the planner's own
      at-target skip, ga100_ff.py:367-372, cited at service.py:2234-2236
      pre-fix line numbers) — the sheet table is what must align.
    - "clearNote": data-driven 1->0 disclosure, rendered on EVERY row that
      actually offers a clear (before has the bit, after does not) — the
      block-8-only replay sentence generalised per 111 F6, with the row's
      OWN documented alias ("clearAlias") where one exists.
    - "disputed": pass-through of the facts-dict flag (block 27) so the
      render side can gate it behind an explicit acknowledgement (111 F5).
    """
    impact = ent.get("impact")
    decoder = ent.get("decoder")
    mask = (1 << width) - 1
    cleared = [i for i in range(width)
               if ((before & mask) >> i) & 1 and not ((after & mask) >> i) & 1]
    clear_note = ""
    if cleared:
        alias = ent.get("clearAlias")
        clear_note = ("cleared = boot-replay of this block's LAST record"
                      + ((" (replayed into %s)" % alias) if alias else "")
                      + " wins — the OTP bits stay burned; earlier records "
                      "still hold them, and re-burning the block is the "
                      "only 'undo'.")
    return {
        "key": key, "kind": kind, "row": row_no,
        "name": ent.get("name") or label,
        "before": before, "after": after, "width": width,
        "hexBefore": ("0x%08X" if width == 32 else "0x%04X") % before,
        "hexAfter": ("0x%08X" if width == 32 else "0x%04X") % after,
        "bits": _fs105_bits(before, after, width),
        "impact": impact if impact else SHEET_IMPACT_FALLBACK,
        "impactHonest": not impact,
        "decoder": decoder if decoder else SHEET_IMPACT_FALLBACK,
        "decoderHonest": not decoder,
        "src": ent.get("src") or src_default,
        "recrow": ent.get("recrow"),
        "zeroDelta": (before & mask) == (after & mask),
        "disputed": bool(ent.get("disputed")),
        "clearNote": clear_note,
        # rev-121b P3b: bits the merged write RETAINS even though
        # this feature does not own them (block 8's nvdec bits) — the
        # render side shows it beside the clear disclosure.
        "retainedBits": ent.get("retainedBits"),
    }


def _feature_sheet_payload(ff, snap, name, per_fbp_gb=None):
    """Task 105: the per-feature detail-sheet payload. Rows are the
    feature's RECIPE words (fields the planner would write), with this
    card's live before -> after values, each carrying its rowfacts impact,
    decoder line, binary source and, where verified, the row it landed at
    in the bench record. Pure read of the snapshot — no plan, queue,
    placement or guard line is touched. Task 146: the payload ALSO
    carries the plain-language lede block for this card's selected
    (currently-available) feature set — built from the very same
    planner feature objects this sheet renders, never a second claim
    source."""
    if name not in ff.FEATURES:
        return {"error": "unknown feature"}
    features, specs = ff.inventory(snap)
    f = features[name]
    # task-172 (173 HIT-4): same refused-but-nothing-pending rule as the
    # inventory — a fully-refused feature is 'blocked', never 'at-target'.
    sheet_changed = ff.has_changes(snap, f, specs)
    sheet_blocked = _blocked_display(f, sheet_changed)
    status = ("blocked" if (f.blocked or (sheet_blocked and not sheet_changed)) else
              "available" if sheet_changed else
              "at-target")
    src_default = (_FF_SOURCE.get(name) or [_FS_SPARK4])[0]
    facts = _FS_ROWS.get(name, {})
    # Word-level after: recompute exactly as make_plan does (field ->
    # block payloads), so every word is 0x---- hex at its block.
    after = dict(snap.blocks)
    for key, value in f.targets.items():
        spec = specs.get(key)
        if spec is not None:
            ff.put_field(after, spec, value)
    recipe_blocks = set()
    for key in f.targets:
        spec = specs.get(key)
        if spec is None:
            continue
        for i in range(spec.width):
            recipe_blocks.add((spec.chain, (spec.start + i) // 16))
    rows = []
    for (chain, blk) in sorted(recipe_blocks):
        key = "ch%db%d" % (chain, blk)
        ent = facts.get(key, {})
        before = int(snap.blocks.get((chain, blk), 0)) & 0xFFFF
        tgt = int(after.get((chain, blk), 0)) & 0xFFFF
        rows.append(_fs105_row(key, ent, "ff",
                               "chain %d block %d" % (chain, blk),
                               before, tgt, 16, src_default))
    # task-114b L3 (113 FS5, M06-M08): column rows render the PLANNER's
    # own completion logic (ga100_ff.py:338-395 column_feature) instead
    # of the old unconditional `before | (1 << burn_bit)`: a field whose
    # physical copies already hold the target is rendered already-at-
    # target (no burn — the planner emits no column record there, the
    # skip at ga100_ff.py:367-372), and a primary/redundant copy
    # mismatch is rendered as the REFUSED row it is (ga100_ff.py:361-363)
    # — never "bits set" and never "already at target".
    summary_cols = []
    # task-172 (171 step 3 / 173 HIT-2 corollary): per-field refusals from
    # the planner. Mismatch rows keep their existing row-derived segment
    # and 'mismatch' state; undo/burn-bit refusals render 'refused' with
    # before == after (no bit move) and a new summary segment.
    refused_reasons = dict(getattr(f, "column_refused", ()) or ())
    for cf in ff.COLUMN_FEATURES.get(name, ()):
        n_rows = len(snap.rows)
        have_both = cf.row < n_rows and (cf.row + 1) < n_rows
        relevant = ((1 << cf.data_bit) |
                    (0 if cf.undo_bit is None else 1 << cf.undo_bit))
        mismatch = have_both and \
            ((int(snap.rows[cf.row]) & relevant) !=
             (int(snap.rows[cf.row + 1]) & relevant))
        physical = ff.column_value(snap.rows, cf) if have_both else None
        if mismatch:
            col_state = "mismatch"
            summary_cols.append("%s: primary/redundant mismatch — not "
                                "programmed (planner refuses)" % cf.name)
        elif cf.name in refused_reasons:
            col_state = "refused"
            summary_cols.append("%s: refused — %s"
                                % (cf.name, refused_reasons[cf.name]))
        elif physical == cf.target:
            col_state = "at-target"
            summary_cols.append("%s: already at native target (skipped)"
                                % cf.name)
        else:
            col_state = "pending"
            summary_cols.append("%s: %s -> %s, two copies"
                                % (cf.name, physical, cf.target))
        for copy in (0, 1):
            r = cf.row + copy
            key = "row%d" % r
            ent = facts.get(key, {})
            before = (int(snap.rows[r]) & 0xFFFFFFFF) if r < n_rows \
                else 0
            tgt = before | (1 << cf.burn_bit) if col_state == "pending" \
                else before
            label = "%s (row %d)" % (cf.name, r)
            if copy and key not in facts:
                label = "(redundant copy of row %d)" % cf.row
            row = _fs105_row(key, ent, "column", label, before, tgt, 32,
                             src_default, row_no=r)
            if col_state == "mismatch":
                row["bits"] = ("primary/redundant mismatch — not "
                               "programmed (planner refuses)")
            if col_state == "refused":
                row["bits"] = ("not programmed — %s"
                               % refused_reasons[cf.name])
            row["colState"] = col_state
            row["colName"] = cf.name
            row["colPhysical"] = physical
            row["colTarget"] = cf.target
            rows.append(row)
    for p in f.iff_patches:
        key = "iff-header" if p.role == "header" else "iff-data"
        ent = facts.get(key, {})
        rows.append(_fs105_row(
            key, ent, "iff", key, int(p.before) & 0xFFFFFFFF,
            int(p.after) & 0xFFFFFFFF, 32, src_default, row_no=p.row))
    # task 182 (177 §2: the feature's coordinates are the four macro rows,
    # like p2p's iff rows): the ss_override sheet table enumerates the
    # SS0/SS1 tuple itself — live before -> verified word per row. On a
    # virgin card before=0 (the proposed words); on a burned card
    # before==after (the records are existing boot instructions —
    # endState stays empty, nothing is re-proposed, 177 §4).
    if name == "ss_override":
        for row in sorted(ff.SS01_ROWS):
            cur = (int(snap.rows[row]) & 0xFFFFFFFF
                   if row < len(snap.rows) else 0xFFFFFFFF)
            rows.append(_fs105_row(
                "iff-row%d" % row, {}, "iff", "row %d" % row, cur,
                int(ff.SS01_ROWS[row]) & 0xFFFFFFFF, 32, src_default,
                row_no=row))
    # Requirement 4: explicit before -> after per word (rows[] carries it);
    # combined END STATE = every word this feature leaves, final hex.
    # task-114b L2/L5: only words this card ACTUALLY changes appear —
    # zero-delta words (incl. a zero-delta block 27) are badged in the
    # table but never part of the changed-word ("Recommended") set.
    end_state = [{"name": r["name"],
                  "label": (("row %s " % r["row"]) if r["row"] is not None
                            else "") + r["key"],
                  "hex": r["hexAfter"],
                  "final": r["after"], "width": r["width"]}
                 for r in rows if r["before"] != r["after"]]
    # task-114b L3 (M06-M08): the summary's column-field claims are
    # rendered FROM the row data above (single source) — the planner's
    # static per-field segments are replaced by the derived ones, so the
    # summary and the table can no longer contradict each other.
    col_prefixes = tuple(cf.name + ":"
                         for cf in ff.COLUMN_FEATURES.get(name, ()))
    summary_kept = [seg for seg in str(f.summary or "").split("; ")
                    if seg and not seg.startswith(col_prefixes)]
    sheet_summary = "; ".join(summary_kept + summary_cols) \
        if (summary_kept or summary_cols) else str(f.summary or "")
    # Requirement 5: DECODER view — skipped entirely when NO word in this
    # feature has a documented decoder reading (no empty shells).
    decoder_skipped = all(r["decoderHonest"] for r in rows) if rows else True
    sources = sorted({r["src"] for r in rows}) or [src_default]
    # Task 146 lede: the feature set the PLANNER would offer on this
    # exact snapshot — the same availability derivation the picker and
    # the burn plan run — with the same per-feature summary strings
    # this sheet renders, so a lede number is its table's number.
    sel = [n for n in ff.FEATURES
           if not features[n].blocked and ff.has_changes(snap, features[n],
                                                         specs)]
    lede = _burn_lede(sel, lambda n: features[n].summary, ff.FEATURES,
                      per_fbp_gb, pin=name)
    return {"name": name, "label": ff.FEATURE_NAMES[name], "status": status,
            "summary": sheet_summary,
            "summaryFromRows": list(summary_cols),
            "blocked": sheet_blocked,
            "notes": list(f.notes), "captured_utc": snap.captured_utc,
            "rows": rows, "endState": end_state,
            "decoderSkipped": decoder_skipped,
            "lede": lede,
            "sources": sources,
            "timeline": {"pass": _FF_PASS.get(name, 2),
                         "record": _FS_TIMELINE.get(name, [_FS_TL_NONE]),
                         "rivals": _FS_RIVALS.get(name, [])}}


def feature_sheet_api(feature=None, bdf=None):
    """GET /api/feature/sheet?name=<feature> — task 105, read-only. The
    per-feature detail sheet's single payload. Snapshot capture mirrors
    inventory_api exactly (mock -> offline reader; hardware -> card_lock
    + read bracket); nothing is programmed on any path."""
    if not feature:
        return {"error": "name required"}
    bdf, err = resolve_target(bdf)
    if bdf is None:
        return {"error": err}
    try:
        from . import ga100_ff as ff
    except ImportError:
        import ga100_ff as ff
    # Task 146: the lede's optional GB pair needs the card's own HBM
    # strap; None (cannot-determine) is the honest default and needs
    # no reader at all.
    per_fbp = _lede_per_fbp_gb(bdf)
    if CFG["mock"]:
        snap, merr = ff_mock_snapshot(ff, bdf)
        if snap is None:
            return {"error": merr}
        try:
            return _feature_sheet_payload(ff, snap, feature, per_fbp)
        except Exception as e:
            return {"error": "%s: %s" % (type(e).__name__, e)}
    drv = driver_of(bdf)
    if drv:
        return {"error": "%s is bound to %s; the feature sheet reads BAR0 "
                         "directly and needs the card unbound" % (bdf, drv)}
    if not acquire_card(3.0):
        return {"error": "card busy — another fuse operation holds the lock"}
    bar = None
    try:
        bar = ff.LinuxBar(bdf)
        snap = ff.capture(bar)
        return _feature_sheet_payload(ff, snap, feature, per_fbp)
    except ff.Refusal as e:
        # 226b (226R AREA 3): the translated lock Refusal reaches the sheet
        # face as its own sentence, never class-prefixed — ff is imported
        # above the mock branch, so the class is always bound here.
        return {"error": str(e)}
    except Exception as e:
        return {"error": "%s: %s" % (type(e).__name__, e)}
    finally:
        if bar is not None:
            try:
                bar.close()
            except Exception:
                pass
        card_lock.release()


# Task-119 (spec rev-118-combined-burn-list.md): chain-1 block 27's
# field attribution stays DISPUTED (task-114b L1/F5 rulings — block 26 is
# ALLSPARK-documented, block 27 is not; rules unchanged by this feature).
_COMBINED_DISPUTED = (27,)


def _combined_journal_error(reason):
    """Journaled error for a refused combined list (task 119 invariant):
    a violated planner invariant is a forensic event, not a silent None."""
    try:
        journal_append(_journal_path(), "combined_list_refused",
                       error=reason)
    except OSError:
        pass  # a missing state dir must not replace the refusal itself


def _word_moving_features(ff, before, specs, invfeat, selected, key,
                          before_word):
    """EVERY selected feature that actually moves a bit on the (chain,
    block) word `key` (current word `before_word`) — the ONE basis for
    both the combined burn list and the per-record `feature` label
    (rev-121b P2): feature-field coverage alone is not ownership; a
    feature whose field spans the word but changes nothing is not named
    (task-114b zero-delta policy). Returns [{feature, cleared, set}] in
    FEATURES order — sheets, combined table and queue labels cannot
    disagree because they run this same recompute.

    Uses the same `put_field` recompute the per-feature sheets use,
    anchored to the same current word (see _feature_sheet_payload,
    rev-118-merge.md M2)."""
    out = []
    for fname in ff.FEATURES:
        if fname not in selected:
            continue
        fa, hit = dict(before), False
        for tkey, value in invfeat[fname].targets.items():
            spec = specs.get(tkey)
            if (spec is None or spec.chain != key[0]
                    or not any((spec.start + i) // 16 == key[1]
                               for i in range(spec.width))):
                continue
            ff.put_field(fa, spec, value)
            hit = True
        if not hit:
            continue
        delta = fa.get(key, 0) ^ before_word
        if delta == 0:
            continue  # zero-delta suppression (114b policy)
        out.append({
            "feature": fname,
            "cleared": [b for b in range(16)
                        if (delta >> b) & 1 and not (fa.get(key, 0) >> b) & 1],
            "set": [b for b in range(16)
                    if (delta >> b) & 1 and (fa.get(key, 0) >> b) & 1],
        })
    return out


def _combined_burn_list(ff, snap, plan, selected, invfeat, specs, before):
    """Combined burn list for the SELECTED feature set: one row per
    planned FF write — per physical (placement row, block): current word,
    merged target word, FF word `(data<<16)|(block<<6)|chain`, and every
    selected feature that actually moves a bit on that word.

    Single source (task 119): built ONLY from the `plan` make_plan just
    produced in this very request — the Record fields ARE the words the
    queue holds, so no parallel planner math exists. The per-feature bit
    moves use the same `put_field` recompute the per-feature sheets use
    (see _feature_sheet_payload), anchored to the same current word, so
    sheets and combined table cannot disagree (rev-118-merge.md M2).

    Server-side invariants enforced here (rev-118-merge.md M1/M3):
      * uniqueness — at most one record per physical row AND per
        (chain, block): FF replay is last-wins per block, so a second
        block-N record would clobber the first; make_plan's replay check
        (ga100_ff.py "Record replay differs") must already have refused
        such a plan. A violation here refuses to RENDER and journals.
      * placement floor — no planned row may reach the card's own IFF
        terminator (rows >= it execute as IFF boot-stream instructions;
        see the FF_DEC_END comment above — 303 on bench-shape cards).
        snapshot.end is that card-derived boundary (validated inside
        make_plan itself via free_rows).
      * zero-delta suppression — a feature whose field spans the block
        but moves no bit on this card's word is NOT listed as touching
        it (task-114b policy: zero-delta words never join the changed
        set)."""
    boundary = snap.end
    rows, seen_rows, seen_blocks = [], set(), set()
    for r in plan.records:
        key = (r.chain, r.block)
        if r.row in seen_rows or key in seen_blocks:
            why = ("combined burn list refused: duplicate physical write "
                   f"(row {r.row}, chain {r.chain} block {r.block}) — a "
                   "second record for one row or block would clobber the "
                   "first on FF replay")
            _combined_journal_error(why)
            return {"error": why}
        if not ff.FF_START <= r.row < boundary:
            why = ("combined burn list refused: planned row "
                   f"{r.row} outside the FF append window below the "
                   f"card's own IFF terminator (this card's boundary is "
                   f"row {boundary}; rows at or above it execute as IFF "
                   "instructions — cite: card-derived iff_boundary; the "
                   "bench-shape example …075 had its terminator at 303, "
                   "which is also the FF_DEC_END fallback 302+1 — not a "
                   "universal floor)")
            _combined_journal_error(why)
            return {"error": why}
        seen_rows.add(r.row)
        seen_blocks.add(key)
        touching = _word_moving_features(ff, before, specs, invfeat,
                                         selected, key, r.before)
        rows.append({"row": r.row, "chain": r.chain, "block": r.block,
                     "before": r.before, "after": r.after,
                     "ffWord": r.word, "touching": touching,
                     "features": [t["feature"] for t in touching],
                     "shared": len(touching) > 1,
                     "disputed": r.chain == 1 and r.block in
                                 _COMBINED_DISPUTED})
    comb = {
        "features": [f for f in ff.FEATURES if f in selected],
        "boundary": boundary,
        "rows": rows,
        "invariant": {
            "unique": "asserted server-side: one record per physical "
                      "row and per (chain, block); a violation refuses "
                      "this list and records the problem in this run's "
                      "report",
            "floor": f"all planned rows below {boundary} (the card's own "
                     "IFF terminator; the FF decoder ends at "
                     f"{boundary - 1} — rows >= {boundary} would "
                     "execute as IFF instructions)",
            "zeroDelta": "features that move no bit on a word are not "
                         "listed for it (task-114b zero-delta policy)",
        },
        "attributionNote": "the per-record `feature` label and this list "
                           "share ONE basis: every selected feature that "
                           "actually moves a bit on the word (zero-delta "
                           "features are not named); labels join several "
                           "features with ' + '",
    }
    comb["markdown"] = _combined_markdown(comb)
    return comb


def _combined_markdown(comb):
    """Markdown rendering of a combined burn list — the SAME row dicts
    the UI table renders from, one text source for the download."""
    feats = " + ".join(comb["features"]) or "(none)"
    lines = [f"# Combined burn list — {feats} selected", "",
             "One row per planned FF write (placement row, block). The",
             "merged target is exactly the word POST /api/ff/plan queues;",
             "FF word form `(data<<16)|(block<<6)|chain`.", "",
             "| Row | Block | Current word | Merged target | FF word "
             "| Bits moved | Features touching the word |",
             "|---|---|---|---|---|---|---|"]
    for r in comb["rows"]:
        bits = "; ".join(
            t["feature"] + ": " + ", ".join(x for x in (
                "bits cleared " + ",".join(str(b) for b in t["cleared"])
                if t["cleared"] else "",
                "bits set " + ",".join(str(b) for b in t["set"])
                if t["set"] else "") if x)
            for t in r["touching"])
        label = " + ".join(r["features"])
        col = f"**{label} (SHARED)**" if r["shared"] else f"**{label}**"
        lines.append(f"| {r['row']} | chain {r['chain']} block {r['block']} "
                     f"| 0x{r['before']:04X} | 0x{r['after']:04X} "
                     f"| 0x{r['ffWord']:08X} | {bits} | {col} |")
    planned = ", ".join(str(r["row"]) for r in comb["rows"])
    shared = sum(1 for r in comb["rows"] if r["shared"])
    lines += ["",
              (f"- Planned rows: {planned} — written from the first blank "
               "row after the last boot FF, which on a card with reserved "
               "headroom means the after-boot-FF BUFFER rows themselves: "
               "the buffer is headroom for the legacy global-zone rule, "
               "not a hardware limit. Every row here is blank, sits after "
               f"its own (chain,block) last record, and is below this "
               "card's IFF terminator (see the floor line). The demo-"
               "card 303 floor describes that one card's boundary, not "
               "a universal one."
               if comb["rows"] else
               "- No FF writes planned for this selection."),
              f"- Shared words: {shared} block(s) touched by more than one "
              "feature; each gets exactly ONE merged write.",
              f"- {comb['invariant']['floor']}.",
              f"- {comb['invariant']['unique']}."]
    if any(r["disputed"] for r in comb["rows"]):
        lines.append("- Disputed attribution: chain-1 block 27's field "
                     "meaning is not documented (task-114b rules "
                     "unchanged) — its bit moves are shown, its "
                     "semantics are not claimed.")
    lines += ["", comb["attributionNote"], ""]
    return "\n".join(lines)


def ff_combined_api(body):
    """POST /api/ff/combined — the combined burn list for a selection,
    on its own wire. Literally re-runs ff_plan_api (same snapshot path,
    same make_plan call, same `combined` section — zero parallel math)
    and returns just that section: {\"combined\": {...}, \"summary\": ...,
    \"captured_utc\": ...}. Refusions pass through with ff_plan_api's
    http code; a violated invariant yields combined.error (400)."""
    code, out = ff_plan_api(body)
    if code != 200 or not isinstance(out, dict):
        return code, out if isinstance(out, dict) else {"error": str(out)}
    comb = out.get("combined")
    comb = comb if isinstance(comb, dict) else {}
    if comb.get("error"):
        return 400, {"error": str(comb["error"])}
    return 200, {"combined": comb, "summary": out.get("summary"),
                 "captured_utc": out.get("captured_utc")}


def ff_plan_api(body):
    """POST /api/ff/plan — feature NAMES -> burn-plan payload. Pure
    computation: make_plan programs nothing, it only compiles the records
    a queue would hold; this route performs NO HARDWARE WRITES on any
    path. Snapshot acquisition mirrors inventory_api exactly:
    resolve_target -> driver-bound refusal ("reads BAR0 directly and
    needs the card unbound") -> card_lock 3 s -> ff.capture bracket.

    Mock behaviour: LIKE inventory_api (whose mock branch computes from
    ff_mock_snapshot through the planner's offline reader), this route is
    deliberately MOCK-ALLOWED — the Simple-mode feature picker must
    compile plans on the demo bench too — so in --mock mode the plan
    computes against ff_mock_snapshot(), the console dump rebuilt through
    the planner's own offline reader. The mock snapshot is preview-only,
    exactly like every other offline archive the planner supports.

    Returns (http_code, payload) like bound_dump_api. Every ga100_ff
    require() refusal (unknown/empty selection, blocked feature, the
    "Need N pool rows..." budget, replay/defect/CP guards) passes through
    VERBATIM as {"error": str(exc)} with a 400 — the UI quotes it to
    users; refusals of the snapshot state itself are 409. Never a
    traceback to the client."""
    features = body.get("features")
    if not isinstance(features, list):
        features = []
    try:
        selected = set(features)
    except TypeError:                      # unhashable member (dict/list)
        return 400, {"error": "features must be a list of feature names"}
    # task 218 (owner reversal of task 216): a SELECTED p2p is no longer
    # dropped — it composes through the EXISTING retarget machinery
    # (make_plan -> p2p_feature: the exact trap-13 recipe and the
    # planner's own guards; a blocked p2p still refuses verbatim there).
    # The task-216 p2p_excluded response fields are gone with this
    # contract; check_queue's retarget pair guards are the queue authority.
    bdf, err = resolve_target(body.get("bdf"))
    if bdf is None:
        return 409, {"error": err}
    try:
        from . import ga100_ff as ff
    except ImportError:
        import ga100_ff as ff
    if CFG["mock"]:
        snap, err = ff_mock_snapshot(ff, bdf)
        if snap is None:
            return 409, {"error": err}
    else:
        drv = driver_of(bdf)
        if drv:
            return 409, {"error": f"{bdf} is bound to {drv}; the burn plan "
                                  "reads BAR0 directly and needs the card "
                                  "unbound"}
        if not acquire_card(3.0):
            return 409, {"error": "card busy — another fuse operation "
                                  "holds the lock"}
        bar = None
        try:
            bar = ff.LinuxBar(bdf)
            snap = ff.capture(bar)
        except ff.Refusal as e:
            return 409, {"error": str(e)}
        except Exception as e:
            return 409, {"error": f"{type(e).__name__}: {e}"}
        finally:
            if bar is not None:
                try:
                    bar.close()
                except Exception:
                    pass
            card_lock.release()
    try:
        plan = ff.make_plan(snap, selected)
    except ff.Refusal as e:
        return 400, {"error": str(e)}
    # Before/after field changes, recomputed exactly as make_plan does
    # (raw block words, so the UI can show every bit that moves).
    invfeat, specs = ff.inventory(snap)
    before = snap.blocks
    after = dict(before)
    for key, value in plan.targets.items():
        ff.put_field(after, specs[key], value)
    changes = [{"chain": chain, "block": block,
                "before": before.get((chain, block), 0), "after": value}
               for (chain, block), value in sorted(after.items())
               if value != before.get((chain, block), 0)]
    out = asdict(plan)
    out["records"] = [{**asdict(r), "word": r.word} for r in plan.records]
    out["column_records"] = [{**asdict(r), "delta": r.delta}
                             for r in plan.column_records]
    out["iff_patches"] = [{**asdict(r), "delta": r.delta}
                          for r in plan.iff_patches]
    # iff_records already carry their literal `word` field (asdict keeps it).
    # p2p's retarget patches rework EXISTING IFF rows in place (no append
    # slots): each patch word rides the queue as its own kind "iff" entry
    # with the before word as `old` — the queue-side policy re-checks the
    # exact retarget words server-side before a Check can pass them.
    # task 182 (180 §3 + the 182b mandatory fix): the server queue IS the
    # canonical burn order — direct rows first, FF in burn_rank order, IFF LAST
    # (validate_burn_queue enforces iff-last; gui.py normalizeQueue ranks
    # the same way; plan.records are row-ascending by construction) — so
    # Simple view, Advanced master-plan view, validator and GUI agree
    # order-for-order. The previous ff->iff->direct emission contradicted
    # the validator's own order rule ("iff macro records must be the LAST").
    out["queue"] = ([{"kind": "direct", "row": r.row, "delta": r.delta}
                     for r in plan.column_records]
                    + [{"kind": "ff", "row": r.row, "word": r.word,
                        "old": r.before} for r in plan.records]
                    + [{"kind": "iff", "row": r.row, "word": r.word}
                       for r in plan.iff_records]
                    + [{"kind": "iff", "row": p.row, "word": p.after,
                        "old": p.before} for p in plan.iff_patches])
    out["changes"] = changes
    # Task 71 (rev-70 S3): ADDITIVE `feature` attribution on
    # records[]/changes[]/queue[] — which selected feature a word belongs
    # to, for the Simple-mode teacher sheets. ONE basis with the combined
    # burn list (rev-121b P2): the features that ACTUALLY MOVE A BIT
    # on this card's word, in FEATURES order, joined with ' + ' — not the
    # last FIELD-COVERAGE contributor, which mislabelled the shared GPC
    # word 'vram' while both the sms sheet and the combined list named it
    # sms (vram's FBPA tail was already at the defect value: zero delta).
    # A field-coverage map remains ONLY for records the FF recompute does
    # not cover (IFF patches, column rows). Pure labelling of the
    # already-built payload; no placement, budget, guard or queue line
    # changed.
    blk_owner, iff_addr, patch_rows = {}, {}, {}
    for _fname in ff.FEATURES:
        if _fname not in selected:
            continue
        for _key in invfeat[_fname].targets:
            _spec = specs.get(_key)
            if _spec is None:
                continue
            for _i in range(_spec.width):
                blk_owner[(_spec.chain, (_spec.start + _i) // 16)] = _fname
        for _addr in invfeat[_fname].iff_targets:
            iff_addr[_addr] = _fname
        for _p in invfeat[_fname].iff_patches:
            patch_rows[_p.row] = _fname
    _moving_label = {}
    for _r in plan.records:
        _t = _word_moving_features(ff, before, specs, invfeat, selected,
                                   (_r.chain, _r.block), _r.before)
        if _t:   # a queued record moves >=1 bit; fall back only if not
            _moving_label[(_r.chain, _r.block)] = \
                " + ".join(x["feature"] for x in _t)

    def _ff_owner(chain_block):
        return _moving_label.get(chain_block,
                                 blk_owner.get(chain_block, ""))
    for rec in out["records"]:
        rec["feature"] = _ff_owner((rec["chain"], rec["block"]))
    for ch in changes:
        ch["feature"] = _ff_owner((ch["chain"], ch["block"]))
    # Attribution follows the queue's canonical order (direct first, FF
    # in burn_rank order, IFF last — task 182) so every entry's feature label sits
    # on ITS OWN queue slot.
    _col_owner = {}
    for _fname, _cfs in ff.COLUMN_FEATURES.items():
        for _cf in _cfs:
            _col_owner[_cf.name] = _fname
    _qi = 0
    for r in plan.column_records:
        out["queue"][_qi]["feature"] = _col_owner.get(r.name, "")
        _qi += 1
    for r in plan.records:
        out["queue"][_qi]["feature"] = _ff_owner((r.chain, r.block))
        _qi += 1
    for r in plan.iff_records:
        out["queue"][_qi]["feature"] = iff_addr.get(r.address, "")
        _qi += 1
    for p in plan.iff_patches:
        out["queue"][_qi]["feature"] = patch_rows.get(p.row, "")
        _qi += 1
    out["combined"] = _combined_burn_list(ff, snap, plan, selected,
                                          invfeat, specs, before)
    out["summary"] = {"ff_records": len(plan.records),
                      "iff_records": len(plan.iff_records),
                      "column_records": len(plan.column_records),
                      "rows_consumed": plan.rows_consumed,
                      "free_rows": plan.free_before,
                      "free_rows_after": plan.free_before - plan.rows_consumed}
    out["captured_utc"] = snap.captured_utc
    return 200, out


# ---- task 221a: the SINGLE server-side master burn plan (unification
# phase 1 — SERVER ONLY; gui.py renders this in phase 2). Owner ruling +
# batch2 arbitration (evidence/220-unify-map.md §3-§6): ONE server-side
# master plan feeds BOTH console modes; the registry (ga100_ff) is THE
# source. On the signed batch2 plan's own BASE (the Nov-18 station dump,
# state_id == the plan's IDV2 — evidence/220 §6.0) the registry
# reproduces ALL 31 signed writes byte-for-byte with the batch2-equivalent
# feature set below (evidence/220 §6.2); placement rows are NOT required
# to coincide (chain/block/data16 are the comparison basis).
# MASTER_DEFAULT_FEATURES is that set — the auto-selected default.
# R3: the registry's bit-clear semantics is canonical (equals the tested
# absolute words on factory-current values — evidence/220 §6.4).
MASTER_DEFAULT_FEATURES = ("sms", "vram", "nvlink", "pcie", "devid", "mig",
                           "nvdec", "nvjpg", "ofa", "ecc", "ss_override")
# Available but NEVER auto-selected (owner: p2p is not part of the full
# unlock — task-218; the others are outside the batch2 recipe).
MASTER_OPT_IN_FEATURES = ("sm_speed", "opengl", "vgx", "p2p")
# Opt-in features that are plain option bits: listed unticked, like p2p.
MASTER_OPTIONAL_COLUMNS = ("opengl", "vgx")
# The batch2 recipe burns whole-block ZERO records at chain-1 blocks
# 9/26/27 (signed words 0x00000241/0x00000681/0x000006C1, data16 0x0000 —
# evidence/220 §6.5). The registry reaches them only COINCIDENTALLY via
# field coverage (blk 9 via the nvjpg field, 26/27 via RECONFIG clearing);
# the ground truth burns them unconditionally, so the master plan keeps
# them by an EXPLICIT rule (union: any block a selected feature changes OR
# a zero-record block) and tags them — never a silent recipe word (R5).
MASTER_ZERO_RECORD_BLOCKS = (9, 26, 27)
MASTER_ZERO_PROVENANCE = "batch2-tested recipe word"
# The compute-unlock chain-1 burn family: the features whose targets are
# chain-1 floorsweep fields. Zero-record blocks ride the plan ONLY while
# this family is present (the invariant test pins both directions).
MASTER_CHAIN1_FEATURES = ("sms", "vram", "nvlink", "mig", "nvdec", "nvjpg",
                          "ofa")

# ---- task 228: the survival-tested confidence ladder (OWNER RULING
# 2026-12-16, verbatim: "if we have burned it on any gpu and it has not
# bricked it then it should be deemed as a successful test"). -----------
# Every planner row gets ONE confidence class, derived from FILES only:
#   TESTED_BENCH — burned on this bench AND read back in a dump taken
#                  after the burn (the word sits at the burned row of a
#                  readable post-burn dump).
#   TESTED_ANY   — burned on a real card that stayed readable after the
#                  burn (journal event + a later dump for that serial),
#                  without a word-level read-back.
#   GUIDE_ONLY   — no burn event for the word anywhere in the corpus.
# Corpus = the fsync'd burn journal (event "verified" — the same source
# /api/burn/history serves) crossed with the saved-dump store; cached on
# journal/dump mtimes. Ground truth for the round-2 upgrades (evidence/
# 228-ladder.md): GPU2 1000000000001 burned 2026-12-04T00:12-00:13 and
# the readable post dump sn-1000000000001/20261204-001544 holds the
# words at the burned rows (zero-record words 0x241/0x681/0x6C1, DEVID
# words 0x416A0942/0x416A0982, FPF words 0x23FE954C/0xFDFD6/0xA62FDFF6);
# the p2p retarget words 0x13AFFC3D/0xFFFFFFFF appear in NO journal
# event and NO dump — GUIDE_ONLY stays (upgrade DENIED, files prove it).
# The lineage strings themselves are NEVER replaced (227c zip contract
# untouched) — the class rides beside them and the corpus may only RAISE
# a class, never downgrade a verified one.
CONF_BENCH, CONF_ANY, CONF_GUIDE = "TESTED_BENCH", "TESTED_ANY", "GUIDE_ONLY"
CONF_RANK = {CONF_GUIDE: 0, CONF_ANY: 1, CONF_BENCH: 2}
# TESTED_ANY gets its own raw tag form naming the survival evidence
# (title= tooltip + report zip only — never visible):
CONF_ANY_RAW = ("survival-tested — burned {ts} on card {serial}; card "
                "readable after the burn (dump {d})")
CONF_BENCH_RAW = ("survival-tested — burned {ts} on card {serial}; word "
                  "read back in the readable post-burn dump {d}")
CONF_BENCH_UA_RAW = ("survival-tested — burn event {ts} attributed by dump "
                     "{d} (word read back at row {row}; card readable)")
# batch2 zero-record words: burned on real cards outside this bench and
# those cards came back working (owner ruling maps TESTED-EXTERNAL here).
CONF_BATCH2_RAW = (MASTER_ZERO_PROVENANCE + " — burned on real cards "
                   "outside this bench; those cards came back working "
                   "(owner ruling 2026-12-16)")

_CONF_CORPUS = {"key": None, "words": {}}


def _lineage_confidence(source, provenance):
    """The class the row's own lineage strings claim; the corpus may only
    raise it (never downgrade a verified class)."""
    if provenance == MASTER_ZERO_PROVENANCE:
        return CONF_ANY
    srcs = [str(s) for s in (source or ())]
    if any(s.startswith("verified burn — ") for s in srcs):
        return CONF_BENCH
    if any(s.startswith("burned-anywhere survived — ") for s in srcs):
        return CONF_ANY
    if any(s.startswith("batch2-tested") for s in srcs):
        return CONF_ANY
    if any(s.startswith("ALLSPARK.md") for s in srcs):
        return CONF_GUIDE
    return None


def _confidence_corpus():
    """word -> (class, raw evidence tag) proven by the burn journal
    crossed with the saved dumps. A burn counts as SURVIVED when a dump
    for that serial exists taken after the burn (card readable after the
    burn = not bricked — the owner ruling); it counts as READ-BACK
    VERIFIED when that dump's row image holds the word at the burned
    row. Keyless (unattributed) events are attributed by dump CONTENT:
    a readable dump taken after the event holding the word at the event
    row proves landing + survival + read-back on a real card."""
    key = []
    try:
        st = os.stat(_journal_path())
        key.append(("j", st.st_mtime_ns, st.st_size))
    except OSError:
        key.append(("j", None))
    try:
        for root, _dirs, files in os.walk(dumps_dir()):
            if "dump.json" in files:
                p = os.path.join(root, "dump.json")
                key.append((p, os.stat(p).st_mtime_ns))
    except OSError:
        pass
    key = tuple(sorted(key))
    if _CONF_CORPUS["key"] == key:
        return _CONF_CORPUS["words"]
    words = {}
    events = []
    try:
        with open(_journal_path()) as f:
            for line in f:
                try:
                    ev = json.loads(line)
                except ValueError:
                    continue
                if ev.get("event") != "verified":
                    continue
                if ev.get("word") is None or ev.get("row") is None:
                    continue
                events.append(ev)
    except OSError:
        events = []
    dumps = []
    try:
        for root, _dirs, files in os.walk(dumps_dir()):
            if "dump.json" not in files:
                continue
            try:
                with open(os.path.join(root, "dump.json")) as f:
                    d = json.load(f)
            except (OSError, ValueError):
                continue
            rows = {}
            for k, v in (d.get("rows") or {}).items():
                try:
                    rows[int(k)] = int(v, 0) if isinstance(v, str) else int(v)
                except (TypeError, ValueError):
                    continue
            dumps.append({"dir": os.path.relpath(root, dumps_dir()),
                          "serial": d.get("serial"),
                          "ts": str(d.get("started") or ""),
                          "rows": rows})
    except OSError:
        dumps = []
    for ev in events:
        w = ev["word"] & 0xFFFFFFFF
        r, ts = ev["row"], str(ev.get("ts") or "")
        ser = ev.get("serial")
        cls = raw = None
        if ser:
            later = [d for d in dumps
                     if d["serial"] == ser and d["ts"] > ts]
            rb = next((d for d in later if d["rows"].get(r) == w), None)
            if rb:
                cls = CONF_BENCH
                raw = CONF_BENCH_RAW.format(ts=ts, serial=ser, d=rb["dir"])
            elif later:
                cls = CONF_ANY
                raw = CONF_ANY_RAW.format(ts=ts, serial=ser,
                                          d=later[0]["dir"])
        else:
            hit = next((d for d in dumps
                        if d["ts"] > ts and d["rows"].get(r) == w), None)
            if hit:
                cls = CONF_BENCH
                raw = CONF_BENCH_UA_RAW.format(ts=ts, d=hit["dir"], row=r)
        if cls and (w not in words
                    or CONF_RANK[cls] > CONF_RANK[words[w][0]]):
            words[w] = (cls, raw)
    _CONF_CORPUS["key"] = key
    _CONF_CORPUS["words"] = words
    return words


def _entry_confidence(entry):
    """{cls, raw} for one plan entry — the lineage class raised by the
    survival corpus, never lowered. None = no confidence chip (unknown
    provenance stays honest: the face shows UNVERIFIED, never a guess)."""
    srcs = [str(s) for s in (entry.get("source") or [])]
    prov = entry.get("provenance")
    cls = _lineage_confidence(srcs, prov)
    raw = None
    if cls == CONF_ANY:
        raw = next((s for s in srcs if s.startswith(
            ("burned-anywhere survived — ", "batch2-tested"))),
            CONF_BATCH2_RAW)
    elif cls == CONF_BENCH:
        raw = next((s for s in srcs if s.startswith("verified burn — ")), "")
    elif cls == CONF_GUIDE:
        raw = next((s for s in srcs if s.startswith("ALLSPARK.md")), "")
    word = entry.get("word")
    if word is None:
        word = entry.get("after")
    if word is not None:
        try:
            hit = _confidence_corpus().get(int(word) & 0xFFFFFFFF)
        except (TypeError, ValueError):
            hit = None
        if hit and (cls is None or CONF_RANK[hit[0]] > CONF_RANK[cls]):
            return {"cls": hit[0], "raw": hit[1]}
    if cls is None:
        return None
    return {"cls": cls, "raw": raw or ""}


# task 228 D3: group headers render in first-time-user English; the
# internal section names ride title= only (visible-language law).
# {group id: (human title, internal title)} — the payload's `title` is
# what every face renders; `title_internal` is machine vocabulary.
MASTER_GROUP_TITLES = {
    "fpf-columns": ("Option-bit columns — written FIRST",
                    "FPF option-bit columns — direct rows (burn FIRST)"),
    "ff-chain1": ("Compute unlock records — cores first, then the group switch",
                  "Compute unlock — chain-1 FF records "
                  "(one per block, in burn order)"),
    "ff-chain2": ("Card identity and PCIe speed records",
                  "Chain-2 FF records — DEVID pair + PCIe speed"),
    "iff-ss": ("Compute override tuple — written LAST",
               "IFF SS0/SS1 compute override — permanent tuple "
               "(burn LAST)"),
    "fpf-extra-opengl": ("OpenGL switch — optional",
                         "OPT_OPENGL_EN rows 6/7 bit 18 — opt-in"),
    "fpf-extra-vgx": ("vGPU switch — optional",
                      "OPT_VGX_EN rows 22/23 bit 19 — opt-in"),
    "iff-retarget-p2p": ("P2P retarget — optional, rewrites two rows "
                         "in place",
                         "P2P trap-13 retarget — opt-in in-place IFF "
                         "rework"),
}


def _master_plan_payload(ff, snap, bdf, requested=None, p2p_snap=None):
    """Compose the ordered master-plan groups from the SAME planner
    objects ff_plan_api renders — never re-derive a word here (the 221a
    single-source rule): column records come from make_plan's
    column_records, FF words from its records (in burn order, merged
    per (chain,block)), IFF rows from its iff_records, and the p2p pair
    from _p2p_retarget_map's own derivation. Every entry carries row(s),
    current/target words, chain/block, feature name(s), the inventory
    provenance/notes (R7: metadata must survive), kind, and per-feature
    blocked+reason when applicable. Refusals ride the payload, never
    dropped (fail-closed groups).

    `p2p_snap` (task 222): when set, the trap-13 retarget is derived from
    THIS snapshot (the saved dump's own row image) instead of
    _p2p_retarget_map's live re-capture — a saved-dump review must never
    mix live-card IFF rows into a plan that claims to be the dump's."""
    invfeat, specs = ff.inventory(snap)
    before = snap.blocks
    # Availability list: the SAME per-feature derivation /api/inventory
    # renders (status/blocked/notes/source/per_die), extended with the
    # master-plan selection metadata (opt_in / default). This is the
    # canary cross-check basis: every inventory feature is listed.
    inv_payload = _inventory_payload(ff, snap, bdf)
    features_out = []
    for f in inv_payload["features"]:
        g = dict(f)
        g["opt_in"] = f["name"] in MASTER_OPT_IN_FEATURES
        g["default"] = f["name"] in MASTER_DEFAULT_FEATURES
        features_out.append(g)
    status = {f["name"]: f["status"] for f in features_out}
    # Default selection = the batch2-equivalent set minus anything the
    # registry blocks ON THIS CARD (a blocked feature never joins the
    # plan; its group carries the refusal verbatim — fail-closed).
    selected = [n for n in MASTER_DEFAULT_FEATURES
                if n in invfeat and status.get(n) != "blocked"]
    if requested is not None:
        unknown = sorted(set(requested) - set(ff.FEATURES))
        if unknown:
            raise ValueError("unknown feature(s): " + ", ".join(unknown))
        req = set(requested)
        selected = [n for n in ff.FEATURES
                    if n in req and status.get(n) != "blocked"]
    sel_set = set(selected)
    plan, refusal = None, ""
    if selected:
        try:
            plan = ff.make_plan(snap, sel_set)
        except ff.Refusal as e:
            refusal = str(e)

    def _notes(name):
        f = invfeat.get(name)
        return list(getattr(f, "notes", ()) or ()) if f is not None else []

    def _source(names):
        src = []
        for n in names:
            for s in _FF_SOURCE.get(n, []):
                if s not in src:
                    src.append(s)
        return src

    def _blocked_of(name):
        return invfeat[name].blocked if name in invfeat else ""

    # ---- group 1: fpf-columns (kind=direct, mirror-pair column records)
    col_owner = {}
    for _fname, _cfs in ff.COLUMN_FEATURES.items():
        for _cf in _cfs:
            col_owner[_cf.name] = _fname
    col_specs = {s.name: s for s in ff.ALL_COLUMN_FIELDS}

    def _column_entry(rec):
        fname = col_owner.get(rec.name, "")
        spec = col_specs.get(rec.name)
        col = rec.row * 32 + rec.bit
        return {
            "kind": "direct",
            "row": rec.row,
            "rows": [rec.row, rec.row ^ 1],   # factory-mirrored pair
            "before": rec.before,
            "after": rec.after,
            "delta_bit": rec.bit,
            "undo_bit": spec.undo_bit if spec is not None else None,
            # RCHK coverage: the delta bit's column AND its pair-partner
            # (col^1 — the undo-bit column; the repair-array gate protects
            # 20/21 and 28/29 as pairs) are protected by the gate.
            "rchk_columns": [col, col ^ 1],
            "field": rec.name,
            "feature": fname,
            "source": _source([fname]) if fname else [],
            "notes": _notes(fname),
            "blocked": _blocked_of(fname),
        }

    fpf_entries = [_column_entry(r) for r in
                   (plan.column_records if plan is not None else [])]
    fpf_group = {
        "id": "fpf-columns",
        "title": "FPF option-bit columns — direct rows (burn FIRST)",
        "kind": "direct",
        "entries": fpf_entries,
        "blocked": "",
        "refusals": [[n, r] for n, r in
                     (getattr(plan, "column_refused", ()) or ())]
        if plan is not None else [],
        "features": [{"name": n, "status": status.get(n, ""),
                      "blocked": _blocked_of(n)}
                     for n in ff.COLUMN_FEATURES],
    }

    # ---- optional option bits (OpenGL, vGPU): listed like p2p, one opt-in
    # group each, never selected. Same planner records; an explicitly
    # requested one is already in the group above.
    extra_groups = []
    for fname in MASTER_OPTIONAL_COLUMNS:
        if fname in sel_set or fname not in invfeat:
            continue
        g = {"id": "fpf-extra-" + fname, "title": "", "kind": "direct",
             "opt_in": True, "entries": [], "blocked": False, "reason": ""}
        if status.get(fname) == "blocked":
            g["blocked"], g["reason"] = True, _blocked_of(fname)
        else:
            try:
                g["entries"] = [dict(_column_entry(r), opt_in=True) for r in
                                ff.make_plan(snap, {fname}).column_records]
            except ff.Refusal as e:
                g["blocked"], g["reason"] = True, str(e)
            if not g["entries"] and not g["blocked"]:
                g["note"] = "Already set on this card."
        extra_groups.append(g)

    # ---- groups 2/3: ff-chain1 / ff-chain2 (merged per-block words)
    def _ff_entry(r):
        key = (r.chain, r.block)
        touching = (_word_moving_features(ff, before, specs, invfeat,
                                          sel_set, key, r.before)
                    if plan is not None else [])
        feats = [t["feature"] for t in touching]
        e = {"kind": "ff", "row": r.row, "chain": r.chain, "block": r.block,
             "before": r.before, "after": r.after, "word": r.word,
             "feature": " + ".join(feats), "features": feats,
             "touching": touching,
             "source": _source(feats), "notes": _notes(feats[0]) if feats
             else [], "blocked": ""}
        if r.chain == 1 and r.block in MASTER_ZERO_RECORD_BLOCKS:
            # batch2 zero-record block: tagged, never silent (R5).
            e["zero_record"] = True
            e["provenance"] = MASTER_ZERO_PROVENANCE
        return e

    recs = plan.records if plan is not None else []
    chain1 = sorted([r for r in recs if r.chain == 1],
                    key=lambda r: ff.burn_rank(r.chain, r.block))
    chain2 = sorted([r for r in recs if r.chain == 2],
                    key=lambda r: ff.burn_rank(r.chain, r.block))
    # Defensive: a record on any other chain (none today — every FIELDS
    # entry is chain 1 or 2) still rides ff-chain1 with its real chain
    # tagged, so no planner output is ever silently dropped.
    chain1 += sorted([r for r in recs if r.chain not in (1, 2)],
                     key=lambda r: r.block)
    chain1_entries = [_ff_entry(r) for r in chain1]
    # Union rule (R5 closure): zero-record blocks 9/26/27 ride the plan
    # EXPLICITLY whenever the compute-unlock chain-1 burn family is
    # present — no longer dependent on coincidental field coverage.
    if any(n in sel_set for n in MASTER_CHAIN1_FEATURES):
        have = {r.block for r in chain1}
        for blk in MASTER_ZERO_RECORD_BLOCKS:
            if blk in have:
                continue
            chain1_entries.append({
                "kind": "ff", "row": None, "chain": 1, "block": blk,
                "before": before.get((1, blk), 0), "after": 0,
                "word": (blk << 6) | 1,
                "feature": "", "features": [], "touching": [],
                "zero_record": True, "provenance": MASTER_ZERO_PROVENANCE,
                "source": [],
                "notes": ["Explicit batch2 zero-record rule: the signed "
                          "plan burns this block's whole-block zero record "
                          "unconditionally; no registry field reaches it on "
                          "this card (field coverage is coincidental — "
                          "evidence/220 §6.5). Not placement-bound: the "
                          "queue allocates the row at burn time."],
                "blocked": "", "synthetic": True})
    chain1_entries.sort(key=lambda e: ff.burn_rank(e["chain"], e["block"]))
    chain1_group = {"id": "ff-chain1",
                    "title": "Compute unlock — chain-1 FF records "
                             "(one per block, in burn order)",
                    "kind": "ff", "chain": 1, "entries": chain1_entries,
                    "zero_record_blocks": list(MASTER_ZERO_RECORD_BLOCKS),
                    "zero_record_provenance": MASTER_ZERO_PROVENANCE}
    chain2_group = {"id": "ff-chain2",
                    "title": "Chain-2 FF records — DEVID pair + PCIe speed",
                    "kind": "ff", "chain": 2,
                    "entries": [_ff_entry(r) for r in chain2]}

    # ---- group 4: iff-ss (the SS0/SS1 tuple — rows DERIVED, never
    # hardcoded; the registry boundary verdict is fail-closed)
    ss = invfeat.get("ss_override")
    ss_group = {"id": "iff-ss",
                "title": "IFF SS0/SS1 compute override — permanent tuple "
                         "(burn LAST)", "kind": "iff", "entries": [],
                "blocked": False, "reason": "", "already_burned": False,
                "refusal": ""}
    if ss is None:
        ss_group["reason"] = "ss_override absent from the inventory"
    elif ss.blocked:
        # boundary verdict: rows are NEVER proposed when the registry
        # boundary does not permit the verified 4-row window (R2).
        ss_group["blocked"] = True
        ss_group["reason"] = ss.blocked
    elif "ss_override" not in sel_set:
        ss_group["note"] = "available but not in the requested selection"
    elif plan is None:
        ss_group["refusal"] = refusal      # budget/replay: fail-closed
    elif not ss.iff_targets:
        ss_group["already_burned"] = True
        ss_group["note"] = ss.summary      # burned: nothing to propose
    else:
        addrs = set(ss.iff_targets)
        for r in (plan.iff_records if plan is not None else []):
            if r.address not in addrs:
                continue
            ss_group["entries"].append({
                "kind": "iff", "row": r.row, "word": r.word,
                "address": r.address, "role": r.role,
                "feature": "ss_override",
                "source": _source(["ss_override"]),
                "notes": _notes("ss_override"), "blocked": ""})

    # ---- group 5: iff-retarget-p2p (opt-in; derived via the SAME
    # _p2p_retarget_map the queue guards consult)
    p2p_group = {"id": "iff-retarget-p2p",
                 "title": "P2P trap-13 retarget — opt-in in-place IFF "
                          "rework", "kind": "iff_patch", "opt_in": True,
                 "entries": [], "blocked": False, "reason": "",
                 "source": _source(["p2p"]), "notes": _notes("p2p")}
    if p2p_snap is not None:
        # task 222 saved-dump review: the retarget from the DUMP's own
        # IFF rows (same planner derivation, offline snapshot) — the
        # live card is never consulted on this path.
        pf = ff.p2p_feature(p2p_snap)
        patches = getattr(pf, "iff_patches", None) or []
        for p in sorted(patches, key=lambda p: p.row):
            p2p_group["entries"].append({
                "kind": "iff_patch", "row": p.row, "before": p.before,
                "after": p.after, "address": p.address, "role": p.role,
                "feature": "p2p", "opt_in": True,
                "source": _source(["p2p"]), "notes": _notes("p2p"),
                "blocked": ""})
        if not patches:
            if "already recorded" in (getattr(pf, "summary", "") or ""):
                p2p_group["already_recorded"] = True
                p2p_group["note"] = pf.summary
            else:
                p2p_group["blocked"] = True
                p2p_group["reason"] = (getattr(pf, "blocked", "") or
                                       "no trap-13 retarget derivable "
                                       "from the saved dump's own rows")
    else:
        retargets = _p2p_retarget_map(bdf, snap=snap)
        if retargets:
            for row in sorted(retargets):
                p = retargets[row]
                p2p_group["entries"].append({
                    "kind": "iff_patch", "row": row, "before": p.before,
                    "after": p.after, "address": p.address, "role": p.role,
                    "feature": "p2p", "opt_in": True,
                    "source": _source(["p2p"]), "notes": _notes("p2p"),
                    "blocked": ""})
        else:
            pf = invfeat.get("p2p")
            if pf is not None and "already recorded" in pf.summary:
                p2p_group["already_recorded"] = True
                p2p_group["note"] = pf.summary
            else:
                p2p_group["blocked"] = True
                p2p_group["reason"] = (_RETARGET_SKIP[0] or
                                       (pf.blocked if pf is not None else "") or
                                       "no trap-13 retarget derivable from the "
                                       "current card snapshot")

    # task 228 D3 + ladder: group headers render in first-time-user
    # English (the internal section names ride title_internal — title=
    # tooltip / zip only), and every row gets ONE confidence class from
    # lineage raised by the survival corpus, never lowered.
    all_groups = [fpf_group, *extra_groups, chain1_group, chain2_group,
                  ss_group, p2p_group]
    for g in all_groups:
        human, internal = MASTER_GROUP_TITLES[g["id"]]
        g["title"] = human
        g["title_internal"] = internal
        for e in g["entries"]:
            c = _entry_confidence(e)
            if c:
                e["confidence"] = c

    return {
        "bdf": bdf,
        "boot_id": snap.boot_id,
        "source_sha256": ff.digest_rows(snap.rows),
        "captured_utc": snap.captured_utc,
        "iff_start": snap.end,
        "free_rows": len(snap.free_rows),
        "requested_features": list(requested) if requested is not None
                            else None,
        "default_features": [n for n in MASTER_DEFAULT_FEATURES
                             if n in invfeat],
        "opt_in_features": [n for n in MASTER_OPT_IN_FEATURES
                            if n in invfeat],
        "selected": selected,
        "features": features_out,
        "groups": all_groups,
        "refusals": [refusal] if refusal else [],
    }


def master_plan_api(bdf=None, requested=None, dump_rel=None):
    """GET /api/master_plan — the SINGLE server-side master burn plan
    (task 221a, unification phase 1). Read-only: this route performs NO
    HARDWARE WRITES on any path — snapshot acquisition mirrors ff_plan_api
    exactly (resolve_target -> driver-bound refusal -> card_lock 3 s ->
    ff.capture bracket; the mock branch computes from ff_mock_snapshot
    through the planner's own offline reader), and the plan composes from
    the SAME ff.make_plan/ff.inventory objects POST /api/ff/plan renders
    (zero parallel word math — the 221a single-source rule).

    `dump_rel` (task 222): when set, the plan is computed from the SAVED
    dump snapshot (master_plan_dump_api) — READ-ONLY REVIEW data, the
    live card is never touched on that path.

    `requested` (optional list of feature names) overrides the
    batch2-equivalent default selection; unknown names refuse with 400.
    Refusals of the snapshot state itself are 409; planner refusals of
    the selection ride the payload as group blocked/refusal state
    (fail-closed), never a bare 500."""
    try:
        from . import ga100_ff as ff
    except ImportError:
        import ga100_ff as ff
    if dump_rel:
        return master_plan_dump_api(ff, dump_rel, requested)
    bdf, err = resolve_target(bdf)
    if bdf is None:
        return 409, {"error": err}
    if CFG["mock"]:
        # task 231: a mock campaign (mock_campaign_worker) holds the card
        # lock exactly like a live hunt — answer the VERBATIM live busy 409
        # so the busy-wait UX is exercised on mocks, never a silent
        # stale-plan answer from the mock snapshot.
        with glitch_lock:
            if GLITCH["running"]:
                return 409, {"error": "card busy — another fuse operation "
                                      "holds the lock"}
        snap, err = ff_mock_snapshot(ff, bdf)
        if snap is None:
            return 409, {"error": err}
    else:
        drv = driver_of(bdf)
        if drv:
            return 409, {"error": f"{bdf} is bound to {drv}; the master plan "
                                  "reads BAR0 directly and needs the card "
                                  "unbound"}
        if not acquire_card(3.0):
            return 409, {"error": "card busy — another fuse operation "
                                  "holds the lock"}
        bar = None
        try:
            bar = ff.LinuxBar(bdf)
            snap = ff.capture(bar)
        except ff.Refusal as e:
            return 409, {"error": str(e)}
        except Exception as e:
            return 409, {"error": f"{type(e).__name__}: {e}"}
        finally:
            if bar is not None:
                try:
                    bar.close()
                except Exception:
                    pass
            card_lock.release()
    try:
        payload = _master_plan_payload(ff, snap, bdf, requested)
    except ff.Refusal as e:
        return 409, {"error": str(e)}
    except ValueError as e:
        return 400, {"error": str(e)}
    except Exception as e:
        return 409, {"error": f"{type(e).__name__}: {e}"}
    return 200, payload


# group ids/titles/kinds of the master plan — reused verbatim by the
# degraded saved-dump payload so a review face never renders empty shells.
# task 228: the human titles (MASTER_GROUP_TITLES) — the degraded payload
# renders the same first-time-user headers as the live plan.
_DUMP_PLAN_GROUP_STUBS = [
    ("fpf-columns", MASTER_GROUP_TITLES["fpf-columns"][0], "direct"),
    ("ff-chain1", MASTER_GROUP_TITLES["ff-chain1"][0], "ff"),
    ("ff-chain2", MASTER_GROUP_TITLES["ff-chain2"][0], "ff"),
    ("iff-ss", MASTER_GROUP_TITLES["iff-ss"][0], "iff"),
    ("iff-retarget-p2p", MASTER_GROUP_TITLES["iff-retarget-p2p"][0],
     "iff_patch"),
]


def master_plan_dump_api(ff, rel, requested=None):
    """GET /api/master_plan?dir=<saved-dump-dir> (task 222) — the master
    plan of a SAVED dump, computed entirely from the dump's own row
    image: the same offline snapshot loader the mock plan path uses
    (_ff_snapshot_from_rows -> ga100_ff.load_offline), the same planner,
    the same traversal guard as dumps_get. The live card is NEVER
    consulted: no resolve_target, no card_lock, no BAR. The payload is
    READ-ONLY REVIEW data — it marks itself source="saved-dump" and
    carries the dump provenance (dir/serial/started/captured) so the UI
    can never present it as the present card's plan.

    Honest degradation: a dump whose stored rows cannot yield the IFF
    geometry (legacy dumps store rows 0-487 only; the boundary lives at
    488+ on such cards) gets every group blocked + the verbatim
    derivation reason — never live-card values, never a bare 500."""
    cand, err = _dump_dir_inside(rel)
    if cand is None:
        return 404, {"error": err}
    try:
        with open(os.path.join(cand, "dump.json")) as f:
            d = json.load(f)
    except FileNotFoundError:
        return 404, {"error": f"no dump.json under {rel}"}
    except OSError as e:
        return 404, {"error": f"dump unreadable: {e}"}
    except ValueError as e:
        return 422, {"error": f"dump.json invalid JSON: {e}"}
    prov = {"dir": rel, "serial": d.get("serial"),
            "started": d.get("started"),
            "captured": d.get("finished") or d.get("started")}
    rows = d.get("rows")
    if not isinstance(rows, dict) or not rows:
        return 409, {"error": "saved dump carries no rows — nothing to "
                              "plan from", "source": "saved-dump",
                     "dump": prov}
    bdf = d.get("bdf") or CFG["bdf"]
    snap, serr = _ff_snapshot_from_rows(ff, rows, bdf,
                                        boot_id="saved-dump:" + rel)
    if snap is None:
        # cannot decode the dump's own geometry (e.g. legacy 0-487
        # window: the IFF boundary is not stored) — degrade honestly.
        reason = ("saved dump cannot be decoded for planning: " + str(serr))
        groups = [{"id": gid, "title": title, "kind": kind, "entries": [],
                   "blocked": True, "reason": reason}
                  for gid, title, kind in _DUMP_PLAN_GROUP_STUBS]
        return 200, {"source": "saved-dump", "read_only_review": True,
                     "dump": prov, "bdf": bdf,
                     "boot_id": "saved-dump:" + rel,
                     "source_sha256": None, "captured_utc": prov["captured"],
                     "iff_start": None, "free_rows": None,
                     "requested_features": list(requested) if requested
                                            is not None else None,
                     "default_features": [], "opt_in_features": [],
                     "selected": [], "features": [], "groups": groups,
                     "refusals": [reason]}
    try:
        payload = _master_plan_payload(ff, snap, bdf, requested,
                                       p2p_snap=snap)
    except ff.Refusal as e:
        return 409, {"error": str(e), "source": "saved-dump", "dump": prov}
    except ValueError as e:
        return 400, {"error": str(e), "source": "saved-dump", "dump": prov}
    except Exception as e:
        return 409, {"error": f"{type(e).__name__}: {e}",
                     "source": "saved-dump", "dump": prov}
    payload["source"] = "saved-dump"
    payload["read_only_review"] = True
    payload["dump"] = prov
    return 200, payload


def ff_policy(layout, row, mirror=False, value=None):
    """Placement-policy verdict for a candidate burn row. Returns a list of
    issues (empty = compliant). Hard-enforced on every burn path.

    With `value` and a layout carrying `last_row_for_record` (task 31,
    chain-keyed per rev-123 B3), the placement rule is PER (CHAIN,
    BLOCK) last-wins: the row must be blank and strictly after the last
    row holding a record for the value's (chain, block) — the controller
    replays FF records in row order and the LAST record per (chain,
    block) wins. The global burn/SM/revert zones are then display
    heuristics only: an already-burned card scatters records to the end of
    the zone, and its blank rows before the global last_occupied are valid
    placements for blocks whose own history ends earlier.
    Without a value (or a layout without the record map) the old
    conservative global zone rule applies.

    With `value`, also refuses IFF records in the FF region: bit 5 of an FF
    word is the invalidation flag — a bit5-set record is not a chain/block/
    data record but an IFF marker, and a stray one can truncate the FF pool
    (a canary burned as 0x00010020 was read back as IFF chain=0 iff=1)."""
    issues = []
    L = layout
    zs, ze = L["burn_zone"]
    dec_end = L.get("ff_dec_end", FF_DEC_END)
    if not isinstance(dec_end, int):
        dec_end = FF_DEC_END
    if row < FF_START or row > FF_END:
        issues.append(f"row {row} is outside the FF record region "
                      f"({FF_START}-{FF_END}) — record-format values in the "
                      f"main array / FPF region brick cards")
    elif row > dec_end:
        issues.append(f"row {row} is inside the IFF instruction stream "
                      f"(this card's decoder boundary is row {dec_end}: the "
                      f"first bit5-set row is IFF_RECORD.start, "
                      f"rev-105-107) — the FF decoder never reads it; "
                      f"the word executes as a pre-firmware instruction at "
                      f"every boot (the …075 brick: DEVID burned at "
                      f"313/314, card stopped enumerating). Records belong "
                      f"in {FF_START}-{dec_end}")
    else:
        if value is not None and (value >> 5) & 1:
            issues.append(f"value 0x{value:08X} has bit 5 set — that is the "
                          f"IFF (invalidation) flag, not an FF record; IFF "
                          f"writes are prohibited (a stray IFF can truncate "
                          f"the FF pool)")
        blmap = L.get("last_row_for_record")
        if value is not None and blmap is not None:
            occ = L.get("occupied_rows") or []
            if row in occ:
                issues.append(f"row {row} is OCCUPIED (non-blank) — FF "
                              f"burns need a blank row")
            ch = value & 0x1F
            blk = (value >> 6) & FF_MAX_BLOCK
            # (chain, block) key only — a missing entry means NO history
            # for this record (start at ff_start); a stale block-only map
            # must never revive the cross-chain clamp (rev-123 B3).
            last = blmap.get(f"ch{ch}b{blk}", FF_START - 1)
            if row <= last:
                issues.append(f"row {row} is not after chain {ch} block "
                              f"{blk}'s last record (row {last}) — last-"
                              f"wins is per (chain, block); a record at or "
                              f"before row {last} would not take effect")
        else:
            if row <= L["last_occupied"]:
                issues.append(f"row {row} is OCCUPIED — boot FFs end at row "
                              f"{L['last_occupied']} ({L['occupied_count']} "
                              f"records)")
            elif row < zs:
                issues.append(f"row {row} is inside the boot-FF buffer — "
                              f"the legacy global-zone rule reserves these "
                              f"{L['buffer']} rows after the last boot FF "
                              f"(row {L['last_occupied']}); a value-checked "
                              f"plan may place records here when they are "
                              f"blank and after their own (chain,block) "
                              f"last record")
            if row > ze:
                if row >= L["revert_zone"][0]:
                    issues.append(f"row {row} is inside the reserved REVERT "
                                  f"tail (rows {L['revert_zone'][0]}-"
                                  f"{L['revert_zone'][1]}) — that space "
                                  f"corrects mistakes; burning it removes "
                                  f"your recovery budget")
                elif row >= L["sm_zone"][0]:
                    issues.append(f"row {row} is inside the reserved SM "
                                  f"re-disable zone (rows {L['sm_zone'][0]}-"
                                  f"{L['sm_zone'][1]})")
    if mirror:
        mrow = row + 1 if row % 2 == 0 else row - 1
        for issue in ff_policy(layout, mrow, False, value):
            issues.append(f"mirror {mrow}: {issue[0].lower()}{issue[1:]}")
    return issues


# ------------------------------- direct (FPF option bits) + IFF macro queue kinds
# razk burned the FPF option-bit column-fuse pairs and the SS0/SS1 IFF macros in the
# SAME campaign as the FF records, under the same window, with the RCHK
# repair-array gate on the direct rows. The console queue now carries them
# as kind="direct" / kind="iff" records; ff_policy stays the FF gate.
IFF_MACRO_ROWS = (484, 485, 486, 487)   # SS0/SS1 WRITE_DW + value slots
IFF_OPCODE_ROWS = (484, 486)            # WRITE_DW words (bit5 = stream start)
# task 182 G1: the GPU2-verified macro words. ONE definition, in the
# planner (ga100_ff.SS01_ROWS, 177 §1) — imported here so the guards and
# the planner can never drift (177 §G1 "one definition, no drift").
try:
    from .ga100_ff import SS01_ROWS
except ImportError:                     # standalone execution
    from ga100_ff import SS01_ROWS


def direct_policy(row, value, old, queued_rows):
    """Main-array / FPF delta write (razk column-fuse steps): row <222, the
    delta must be a pure bit-set with NO record-format low bits, and the
    mirror pair partner must be queued too (rows 2/3, 6/7, 48/49 are
    factory-mirrored — a half-pair burns divergent halves)."""
    issues = []
    if not 0 <= row < FF_START:
        issues.append(f"direct row {row} is not < {FF_START}")
    never = never_write_reason(row, value, "direct")
    if never:
        issues.append(never)
    delta = (value & ~old) & 0xFFFFFFFF
    if delta == 0:
        issues.append(f"row {row}: delta is zero — nothing to burn")
    if delta & 0x1F:
        issues.append(f"row {row}: delta 0x{delta:08X} has record-format low "
                      "bits (chain field) — direct writes set option bits "
                      "only, never an FF record shape")
    if (row ^ 1) not in queued_rows:
        issues.append(f"row {row}: mirror pair partner row {row ^ 1} is not "
                      "queued — direct pairs must burn together")
    return issues


def iff_policy(layout, row, value, ff_rows):
    """SS0/SS1 IFF macro word: one of rows 484-487, EXACTLY the
    GPU2-verified word for that row (task 182 G1 — the slot accepts
    strictly fewer words than the old bit5-shape rule: today's hole,
    ANY bit5-set value at 484/486 and ANY value at 485/487, is closed),
    row blank, and every FF record must sit BELOW it (the first bit5 row
    becomes IFF_RECORD.start; FF records at or above it would stop being
    replayed)."""
    never = never_write_reason(row, value, "iff")
    issues = [never] if never else []
    if row not in IFF_MACRO_ROWS:
        issues.append(f"iff row {row} outside the macro slots "
                      f"{IFF_MACRO_ROWS[0]}-{IFF_MACRO_ROWS[-1]}")
    if row in IFF_MACRO_ROWS and SS01_ROWS.get(row) != value:
        issues.append(f"iff row {row}: value 0x{value:08X} is not the "
                      f"GPU2-verified macro word 0x{SS01_ROWS[row]:08X} — "
                      "only the SS0/SS1 tuple may burn in the macro slots")
    if row in IFF_OPCODE_ROWS and not (value >> 5) & 1:
        issues.append(f"iff row {row}: value 0x{value:08X} has bit 5 clear — "
                      "the WRITE_DW opcode words (484/486) carry the IFF "
                      "stream-start bit; value words (485/487) do not")
    if row in (layout.get("occupied_rows") or []):
        issues.append(f"iff row {row} is occupied — macro slots must be blank")
    below = [r for r in ff_rows if r >= row]
    if below:
        issues.append(f"FF record rows {sorted(set(below))} are at or above "
                      f"iff row {row} — burning bit5 at {row} moves "
                      "IFF_RECORD.start there and those FF records would "
                      "never replay")
    return issues


def rir_live_columns(rd, wr):
    """Columns targeted by VALID live RIR repair entries. RIR rows 512-519
    are read under DEBUGCTRL=2 (executor context only — this function is
    the sole DEBUGCTRL writer outside arm/window checks, and it restores
    DEBUGCTRL=0 in a finally). 16-bit entries: entry&1 = valid,
    entry>>2 = column (column = row*32+bit). Two passes, UNION: a read
    flap must never hide a repair entry from the gate."""
    dbg = rd(DEBUGCTRL)
    if dbg != 0:
        wr(DEBUGCTRL, 0)
        time.sleep(0.05)
    cols = {}
    wr(DEBUGCTRL, 2)
    time.sleep(0.05)
    try:
        for _pass in range(2):
            for r in range(512, 520):
                v = read_row_via(rd, wr, r)
                for half in (v & 0xFFFF, (v >> 16) & 0xFFFF):
                    if half & 1:
                        cols.setdefault(half >> 2, (r, half))
    finally:
        wr(DEBUGCTRL, 0)
        time.sleep(0.05)
    return cols


def rchk_gate(rd, wr, direct_recs):
    """razk RCHK: every delta bit's column (row*32+bit) AND its pair-
    partner column (col^1 — the undo-bit column, razk protected 20/21 and
    28/29 as pairs) are protected; refuse the campaign when a live RIR
    repair entry targets a protected column (burning into a repaired HBM
    column is the repair-array collision razk's RCHK section exists for)."""
    protected = {}
    for rec in direct_recs:
        delta = (rec["value"] & ~rec.get("old", 0)) & 0xFFFFFFFF
        for b in range(32):
            if (delta >> b) & 1:
                col = rec["row"] * 32 + b
                protected[col] = (rec["row"], b)
                protected[col ^ 1] = (rec["row"], b)
    try:
        cols = rir_live_columns(rd, wr)
    except Exception as e:
        return {"ok": False, "error": f"RIR read failed — refusing direct "
                f"burns blind: {e}", "protected": sorted(protected),
                "hits": []}
    hits = [{"column": c, "rir_row": cols[c][0], "rir_entry": cols[c][1],
             "protected_by": {"row": protected[c][0], "bit": protected[c][1]}}
            for c in sorted(cols) if c in protected]
    return {"ok": not hits, "protected": sorted(protected), "hits": hits,
            "live_repair_columns": sorted(cols)}


# ---------------------------------------------------------------- task 69: A100 rebrand quick-add
# DEVID FF records (chain 2): DEVIDA = fuse offset 37, DEVIDB = offset 38;
# word = data16<<16 | offset<<6 | chain. The data16 word is ground truth
# from rev-44: data = devid<<1 = 0x416A -> 0x416A0942 / 0x416A0982.
# Only SKUs whose data word is PROVEN are offered (owner decision: the
# 40GB 0x20F1 entry was removed — its data-field encoding was never
# verified end-to-end, and a wrong DEVID word is an OTP brick).
# Rows are never hardcoded — the plan picks the first legal rows from
# the LIVE layout through ff_policy (per-block last-wins, blank target,
# IFF refusal all encoded there).
REBRAND_DEVID_OFFS = (("DEVIDA", 37), ("DEVIDB", 38))
REBRAND_SKUS = {
    "80": {"label": "A100 80GB PCIe (0x20B5)", "devid": 0x20B5, "data": 0x416A},
}


def rebrand_words(sku):
    """[(name, word)] for a rebrand SKU, in burn order (DEVIDA, DEVIDB)."""
    s = REBRAND_SKUS[sku]
    return [(name, (s["data"] << 16) | (off << 6) | 2)
            for name, off in REBRAND_DEVID_OFFS]


def _rebrand_taken_rows(taken):
    """task 207: normalise the optional `taken` argument into a set of row
    numbers. Accepts a single int, a list/tuple/set of ints, or a
    comma-separated string (the GET route's ``?taken=299,300``). Empty,
    absent, blank, or non-integer tokens contribute nothing — an empty set
    reproduces the legacy row scan byte-for-byte. Garbage tokens are
    skipped, never fatal: the real collision guard is validate_burn_queue's
    duplicate-row refusal, not this hint."""
    if taken is None:
        return set()
    if isinstance(taken, int):
        return {taken}
    if isinstance(taken, (list, tuple, set, frozenset)):
        items = list(taken)
    else:
        items = str(taken).split(",")
    out = set()
    for it in items:
        if isinstance(it, int):
            out.add(it)
            continue
        s = str(it).strip()
        if not s:
            continue
        try:
            out.add(int(s))
        except ValueError:
            continue
    return out


def rebrand_plan(sku, bdf=None, taken=None):
    """Plan the DEVID A/B pair for a rebrand SKU: exact words + the first
    legal FF rows (DEVIDA first, DEVIDB on the next legal row after it),
    every placement validated through ff_policy before returning. This
    PLANS queue entries only — burning still goes through the queue.

    task 207: `taken` optionally names rows the CALLER already holds — the
    rows the live burn queue occupies. The row scan treats them as
    non-blank and steps over them (under the same ff_policy), so an identity
    pair composed while a session queue is already filled never lands on a
    row that queue already claimed (the live dump still reads those queued-
    but-unburned rows blank, which is exactly the duplicate-row collision
    this closes). Absent/empty `taken` -> the legacy scan, byte-identical."""
    sku = (sku or "80").strip()
    if sku not in REBRAND_SKUS:
        return {"error": f"unknown sku '{sku}' "
                         f"(use {' or '.join(sorted(REBRAND_SKUS))})"}
    taken_rows = _rebrand_taken_rows(taken)
    L = ff_layout(bdf)
    if "error" in L:
        return {"error": L["error"]}
    devid = REBRAND_SKUS[sku]["devid"]
    records = []
    # rows to steer around: the caller's taken rows PLUS the rows this plan
    # itself assigns (DEVIDA/DEVIDB must not share a row). Seeded empty when
    # `taken` is absent/empty -> identical to the pre-207 scan.
    assigned = set(taken_rows)
    prev_row = FF_START - 1
    dec_end = L.get("ff_dec_end", FF_DEC_END)
    if not isinstance(dec_end, int):
        dec_end = FF_DEC_END
    for name, value in rebrand_words(sku):
        row = next((r for r in range(prev_row + 1, dec_end + 1)
                    if r not in assigned and not ff_policy(L, r, False, value)),
                   None)
        if row is None:
            return {"error": f"no legal FF row for {name} "
                             f"(0x{value:08X}) after row {prev_row} — "
                             f"decoder window rows {FF_START}-{dec_end} "
                             f"are full on this card (boundary set by its "
                             f"bit5 IFF terminator, rev-105); a "
                             f"record burned above {dec_end} arms an IFF "
                             f"boot instruction and bricks the card"}
        assigned.add(row)
        prev_row = row
        records.append({"row": row, "value": value, "old": 0,
                        "label": f"{name} → 0x{devid:04X}"})
    return {"sku": sku, "devid": devid, "records": records}


# ---------------------------------------------------------------- FF decode + read-only preview
# Verified FF-record field map (same as the Explorer tab's JS ffDecode):
#   chain = word[4:0], iff = bit 5, block = word[15:6], data = word[31:16]
# The controller replays FF records in row order; the LAST record per
# (chain, block) key wins. An IFF record (bit 5) truncates the pool.
FF_BLOCK_NAMES = {(1, 8): "GPC_DISABLE", (1, 19): "FBP_DISABLE"}
FF_UNIT_PREFIX = {8: "GPC", 19: "FBP"}
FF_UNIT_WIDTH = {8: 8, 19: 12}     # GPC count / FBP count (fusedump live_fbp)
FF_SUBSET_CAP = 12                 # hazard enumeration cap (2^12 subsets)

# FF bitstream field catalog (170HX-RAY logical_field_catalog, verified vs
# batch1/batch2 and live shadow planes). Global bit g lives in block g//16,
# data bit g%16 — so a 16-bit data word can carry bits of MULTIPLE logical
# fields. Block 8 carries the FBPA_DISABLE tail (global 128-130 = FBPA bits
# 21-23) ALONGSIDE GPC_DISABLE (131-138): a data=0x0000 record that zeroes
# GPC_DISABLE also clears the FBPA tail. Live incident 2026-11-24
# (SN SERIAL-D): 0x00000201 at row 330 enabled FBPA bits 22/23 which
# FBPA_DEFECTIVE=0xC03000 says are DEAD → GFW boot stalls, PCIe stuck at
# Gen1 x4, driver "GPU failed probe-time init, open returning -EIO".
FF_FIELDS = {
    1: [("FBIO_DISABLE", 83, 24), ("FBPA_DISABLE", 107, 24),
        ("GPC_DISABLE", 131, 8),
        ("TPC_GPC0_DISABLE", 187, 8), ("TPC_GPC1_DISABLE", 195, 8),
        ("TPC_GPC2_DISABLE", 203, 8), ("TPC_GPC3_DISABLE", 211, 8),
        ("TPC_GPC4_DISABLE", 219, 8), ("TPC_GPC5_DISABLE", 227, 8),
        ("TPC_GPC6_DISABLE", 235, 8), ("TPC_GPC7_DISABLE", 243, 8),
        ("PES_DISABLE", 251, 24), ("FBP_DISABLE", 307, 12),
        ("ROP_L2_DISABLE", 319, 24), ("NVLINK_DISABLE", 368, 3),
        ("SYS_PIPE_DISABLE", 372, 8)],
    2: [("PCIE_DEVIDA", 593, 16), ("PCIE_DEVIDB", 609, 16)],
}
# Dead-silicon readout per disable plane (BAR0, readable at DSOV=1 too).
FF_FIELD_DEFECT = {
    "GPC_DISABLE": 0x8205C4, "FBP_DISABLE": 0x8205CC,
    "FBPA_DISABLE": 0x8205D0, "FBIO_DISABLE": 0x8205D4,
    "ROP_L2_DISABLE": 0x8205E8, "PES_DISABLE": 0x820698,
    "NVLINK_DISABLE": 0x82068C, "SYS_PIPE_DISABLE": 0x8203AC,
}
FF_FIELD_DEFECT.update({f"TPC_GPC{i}_DISABLE": off
                        for i, off in fd.TPC_DEFECT_FF.items()})


def ff_fields_for(chain, block):
    """Logical fields overlapping a block's 16-bit data window.
    [{name, g, w, dlo, n, fbit0}]: field spans global bits [g, g+w);
    the overlap sits at data bits [dlo, dlo+n) and field bits
    [fbit0, fbit0+n). A block may carry several fields."""
    lo = block * 16
    out = []
    for name, g, w in FF_FIELDS.get(chain, ()):
        a, b = max(g, lo), min(g + w, lo + 16)
        if a < b:
            out.append({"name": name, "g": g, "w": w, "dlo": a - lo,
                        "n": b - a, "fbit0": a - g})
    return out


def ff_block_label(chain, block):
    """Display name for a (chain, block) key — ALL fields it carries."""
    names = [f["name"] for f in ff_fields_for(chain, block)]
    return " + ".join(names) if names else None


def ff_decode(word):
    """Decode an FF record word with the verified field map."""
    return {"chain": word & 0x1F, "iff": (word >> 5) & 1,
            "block": (word >> 6) & 0x3FF, "data": (word >> 16) & 0xFFFF}


def ff_key(word):
    """The controller's last-wins key for a record word: (chain, block)."""
    return (word & 0x1F, (word >> 6) & 0x3FF)


def ff_decode_if(row, word):
    """Decode for display when row is in the FF record region and the word
    is a live (non-blank, non-IFF) record; None otherwise."""
    if row < FF_START or row > FF_END or word in (0, 0xFFFFFFFF) \
            or (word >> 5) & 1:
        return None
    d = ff_decode(word)
    d["name"] = ff_block_label(d["chain"], d["block"]) or \
        FF_BLOCK_NAMES.get((d["chain"], d["block"]))
    d["fields"] = ff_field_values(d["chain"], d["block"], d["data"])
    return d


def ff_field_values(chain, block, data):
    """Per-field decoded values carried by one data word:
    [{name, value, bits}] — value = the field bits this block contributes,
    bits = the field-bit indices it contributes."""
    out = []
    for f in ff_fields_for(chain, block):
        v = (data >> f["dlo"]) & ((1 << f["n"]) - 1)
        bits = [f["fbit0"] + i for i in range(f["n"]) if (v >> i) & 1]
        out.append({"name": f["name"], "value": v, "bits": bits,
                    "fbit0": f["fbit0"], "n": f["n"]})
    return out


def ff_mask_effect(key, data_from, data_to):
    """Human line describing the decoded-mask change for EVERY logical
    field the block's data word carries (the Nov-24 brick was the FBPA
    tail bits riding in a 'GPC_DISABLE' word); None for unknown keys."""
    parts = []
    for f in ff_fields_for(key[0], key[1]):
        m = (1 << f["n"]) - 1
        m0 = (data_from >> f["dlo"]) & m
        m1 = (data_to >> f["dlo"]) & m
        name = f["name"]
        if not name.endswith("_DISABLE"):           # DEVID-style raw field
            if m0 != m1:
                parts.append(f"{name} 0x{m0:X} → 0x{m1:X}")
            continue
        unit = name[:-len("_DISABLE")]
        un = [f["fbit0"] + i for i in range(f["n"])
              if (m0 >> i) & 1 and not (m1 >> i) & 1]
        mk = [f["fbit0"] + i for i in range(f["n"])
              if (m1 >> i) & 1 and not (m0 >> i) & 1]
        if un:
            parts.append(f"{name}: unmasks "
                         + "/".join(f"{unit}{i}" for i in un))
        if mk:
            parts.append(f"{name}: masks "
                         + "/".join(f"{unit}{i}" for i in mk))
    return ", ".join(parts) or None


class ReadOnlyFuse:
    """Card handle for the preview path: reads pass through; writes are
    allowed ONLY on the CMD_READ controller path (FUSEADDR, FUSECTRL=CMD_READ,
    EN_SW_OVERRIDE clear/restore). Any other write — FUSEWDATA, GPIO19/
    TRIGGER, WDATA_SECURE/SBFE, CMD_WRITE/CMD_SENSE — RAISES: a preview
    that could latch is a bug, not a warning. CMD_READ is gated by
    FUSECTRL_PLM, not EFP, so this path works on a cold-booted card."""

    def __init__(self, rd, wr):
        self._rd, self._wr = rd, wr

    def __call__(self, off):
        return self._rd(off)

    def wr(self, off, val):
        if off == FUSEADDR or off == EN_SW_OVERRIDE \
                or (off == FUSECTRL and (val & 3) == CMD_READ):
            return self._wr(off, val)
        raise RuntimeError(f"preview write refused: 0x{off:05X} = 0x{val:08X}")


class MockFuseReader:
    """Read-only handle over mock rows + mock status registers: models the
    CMD_READ controller path so burn_preview runs UNCHANGED in mock mode —
    the one burn-adjacent feature mock allows (zero real hardware touched)."""

    def __init__(self, rows, status):
        self.rows = {int(k): v for k, v in rows.items() if isinstance(v, int)}
        self.r = {off: status.get(name, 0)
                  for name, off in fd.STATUS_REGS.items()}
        # shadow/defect mirrors too — the plane gate reads the DEFECTIVE
        # registers off the same handle
        for name, off in fd.SHADOW_REGS.items():
            self.r.setdefault(off, status.get(name, 0))
        for i, off in fd.TPC_DEFECT_FF.items():
            self.r.setdefault(off, status.get(f"TPC_DEFECTIVE_GPC{i}", 0))
        self.r[FUSECTRL] = self.r.get(FUSECTRL) or (4 << 16)   # idle
        self.wr_calls = []

    def __call__(self, off):
        if off == FUSERDATA:
            return self.rows.get(self.r.get(FUSEADDR, 0), 0)
        return self.r.get(off, 0)

    def wr(self, off, val):
        self.wr_calls.append((off, val))
        if off == FUSEADDR:
            self.r[FUSEADDR] = val
        elif off == FUSECTRL and (val & 3) == CMD_READ:
            self.r[FUSECTRL] = 4 << 16
        elif off in (EN_SW_OVERRIDE, DEBUGCTRL):
            # DEBUGCTRL: the RCHK gate's RIR read (rir_live_columns) needs
            # it; the mock models it as plain state, zero hardware.
            self.r[off] = val
        else:
            raise RuntimeError(f"preview write refused: 0x{off:05X} = 0x{val:08X}")


def _mock_reader(d):
    """MockFuseReader whose DEFECTIVE registers come from the mock's own
    physical fuse rows — the planner's source (ga100_ff.physical_defect), so
    the gate and the plan judge the same card. An explicit status value wins."""
    try:
        from . import ga100_ff as ff
    except ImportError:
        import ga100_ff as ff
    mr = MockFuseReader(d.get("rows", {}), d.get("status", {}))
    rows = [mr.rows.get(i, 0) for i in range(ff.ROW_COUNT)]
    for spec in ff.FIELDS.values():
        if spec.defect_slices and spec.defect_register \
                and not mr.r.get(spec.defect_register):
            mr.r[spec.defect_register] = ff.physical_defect(rows, spec)
    return mr


def _ff_pool(rd, wr):
    """Read the FF record pool (rows FF_START..FF_END) via CMD_READ.
    Stops at the first IFF record (bit 5) — an IFF truncates the pool the
    controller replays. Returns {row: word} of non-blank FF records.
    RAISES RuntimeError on an unreadable row: a missing record would make
    the collision and plane checks pass on an incomplete picture."""
    pool = {}
    for r in range(FF_START, FF_END + 1):
        v = read_row_via(rd, wr, r)
        if v in (0, 0xFFFFFFFF):
            continue
        if (v >> 5) & 1:
            break
        pool[r] = v
    return pool


FF_POOL_SWEEPS = 3      # sweeps allowed to find two that agree


def _ff_pool_certified(rd, wr):
    """FF pool backed by two CONSECUTIVE identical sweeps. A disturbed
    CMD_READ returns a wrong word without any error, so one sweep is not
    evidence. RAISES RuntimeError when no consecutive pair agrees."""
    prev = _ff_pool(rd, wr)
    for _ in range(FF_POOL_SWEEPS - 1):
        cur = _ff_pool(rd, wr)
        if cur == prev:
            return cur
        diff = sum(prev.get(r) != cur.get(r) for r in set(prev) | set(cur))
        prev = cur
    raise RuntimeError(f"fuse reads are unstable — {diff} row(s) changed "
                       "between consecutive sweeps")


def _read_defect(rd, off):
    """DEFECTIVE readout, or None when it cannot be trusted: read error,
    PRI error pattern (0xBADxxxxx), dead bus, or two reads that differ."""
    try:
        a, b = rd(off), rd(off)
    except Exception:
        return None
    if not isinstance(a, int) or a != b or a == 0xFFFFFFFF \
            or (a >> 20) == 0xBAD:
        return None
    return a & 0xFFFFFF


def _ff_collisions(pool, key, exclude_rows):
    """Every pool record sharing the after-word's (chain, block) key,
    row-ordered, with the LAST-WINS verdict for a record burned at
    max(exclude_rows). A same-key record at EXACTLY a burned row is
    excluded from the list (it is overwritten in place) but reported as
    own_row so the panel can caption it honestly."""
    recs = [{"row": r, "word": w, "decode": ff_decode(w)}
            for r, w in sorted(pool.items())
            if ff_key(w) == key and r not in exclude_rows]
    top = max(exclude_rows)
    own = sorted(r for r in pool
                 if ff_key(pool[r]) == key and r in exclude_rows)
    lose = [c["row"] for c in recs if c["row"] > top]
    verdict = f"LOSE to row {max(lose)}" if lose else "WILL WIN"
    return {"key": {"chain": key[0], "block": key[1]},
            "name": ff_block_label(*key) or FF_BLOCK_NAMES.get(key),
            "records": recs, "preview_row": top, "last_wins": verdict,
            "own_row": own[0] if own else None}


def _ff_field_plane(pool, chain, name, override=None):
    """Winning FF plane value for one logical field: for every block the
    field spans, the LAST pool record with key (chain, block) wins; the
    assembled field bits form the plane. override=(row, value) applies an
    about-to-burn record (it wins its block at its row). Returns
    (plane, {block: (row, data)})."""
    spec = next(((g, w) for n, g, w in FF_FIELDS.get(chain, ())
                 if n == name), None)
    if spec is None:
        return 0, {}
    g, w = spec
    winners = {}
    for r, word in pool.items():
        if (word & 0x1F) != chain:
            continue
        blk = (word >> 6) & 0x3FF
        if blk * 16 >= g + w or blk * 16 + 16 <= g:
            continue
        cur = winners.get(blk)
        if cur is None or r > cur[0]:
            winners[blk] = (r, (word >> 16) & 0xFFFF)
    if override:
        row, value = override
        blk = (value >> 6) & 0x3FF
        if (value & 0x1F) == chain and blk * 16 < g + w \
                and blk * 16 + 16 > g:
            cur = winners.get(blk)
            if cur is None or row >= cur[0]:
                winners[blk] = (row, (value >> 16) & 0xFFFF)
    plane = 0
    for blk, (_r, data) in winners.items():
        for fb in range(w):
            gb = g + fb
            if blk * 16 <= gb < blk * 16 + 16 and (data >> (gb - blk * 16)) & 1:
                plane |= 1 << fb
    return plane, winners


def _ff_plane_gate(pool, burn_rows, value, rd):
    """THE BRICK GATE. A record does not only write its headline field:
    its 16-bit data word feeds EVERY logical field overlapping its block,
    and last-wins makes the record authoritative for the whole plane
    those blocks assemble. Reconstruct each touched plane with the record
    applied and compare against the card's own DEFECTIVE readout: a bit
    that is defective but no longer disabled = dead silicon ENABLED =
    GFW boot stall / -EIO (Nov-24 brick: block-8 data=0 cleared the FBPA
    tail and enabled two dead FBPA partitions). blocking=True when the
    record newly enables defective units. rd reads are plain BAR0 reads
    (defect mirrors answer at DSOV=1 and DSOV=0 alike). An unreadable
    DEFECTIVE register also blocks, and is listed in `unreadable`: unknown
    is never treated as "no defects"."""
    chain, block = value & 0x1F, (value >> 6) & 0x3FF
    row = max(burn_rows)
    fields, blocking, newly_bits, unreadable = [], False, [], []
    for f in ff_fields_for(chain, block):
        name = f["name"]
        if not name.endswith("_DISABLE") or name not in FF_FIELD_DEFECT:
            continue
        defect = _read_defect(rd, FF_FIELD_DEFECT[name])
        if defect is None:
            unreadable.append(name)
            continue
        before, _ = _ff_field_plane(pool, chain, name)
        after, _ = _ff_field_plane(pool, chain, name,
                                   override=(row, value))
        newly = defect & before & ~after          # dead units this record
        enabled = defect & ~after                 # dead units left enabled
        newly &= (1 << f["w"]) - 1
        enabled &= (1 << f["w"]) - 1
        unit = name[:-len("_DISABLE")]
        fields.append({"name": name, "before": before, "after": after,
                       "defective": defect, "enabled_defective": enabled,
                       "newly_enabled": newly,
                       "newly_units": [i for i in range(f["w"])
                                       if (newly >> i) & 1]})
        if newly:
            blocking = True
            newly_bits.append(f"{name} "
                              + "/".join(f"{unit}{i}" for i in
                                         [b for b in range(f["w"])
                                          if (newly >> b) & 1]))
    why = []
    if newly_bits:
        why.append("enables DEFECTIVE silicon: " + "; ".join(newly_bits))
    if unreadable:
        blocking = True
        why.append("cannot read this card's defect map for "
                   + ", ".join(unreadable))
    return {"fields": fields, "blocking": blocking,
            "unreadable": unreadable, "reason": "; ".join(why) or None}


def _remapper_gate(rd, wr, records):
    """Read-only gate for the row remapper (bit 5 of rows 48/49): it cannot
    be undone and stops ECC working on a card whose ECC is locked. Returns
    an error string or None."""
    collected = [r for r in records
                 if r.get("kind") == "direct" and r["row"] in (48, 49)
                 and (r["value"] & (1 << 5))]
    if not collected:
        return None
    try:
        en_sw = rd(EN_SW_OVERRIDE)
        if en_sw != 0:
            wr(EN_SW_OVERRIDE, 0)
            time.sleep(0.05)
        try:
            values = {}
            for row in [6, 7] + [r["row"] for r in collected]:
                values[row] = read_row_via(rd, wr, row)
                if read_row_via(rd, wr, row) != values[row]:
                    raise RuntimeError(f"row {row} reads differently twice")
        finally:
            if en_sw != 0:
                wr(EN_SW_OVERRIDE, en_sw)
                time.sleep(0.05)
    except Exception as e:
        return f"cannot check the row remapper: {e}"
    remaining = [r for r in collected
                 if not (values[r["row"]] & (1 << 5))]
    if not remaining:
        return None
    if (values[6] & (1 << 29)) or (values[7] & (1 << 29)):
        return ("error correction is permanently switched off in this card's fuses, "
                "so the row remapper must not be burned: it cannot be undone and "
                "could stop drivers from forcing error correction on")
    ecc_on = {6: bool(values[6] & (1 << 28)),
              7: bool(values[7] & (1 << 28))}
    for rec in records:
        if rec.get("kind") == "direct" and rec["row"] in (6, 7):
            if rec["value"] & (1 << 28):
                ecc_on[rec["row"]] = True
        if rec in remaining and not (ecc_on[6] and ecc_on[7]):
            return ("error correction has to be on before the row remapper "
                    "is burned: it cannot be undone")
    return None


def _queue_plane_gate(rd, wr, records):
    """THE BRICK GATE for a burn queue: apply the FF records in burn order
    (mirror rows included) and refuse when ANY step newly enables defective
    silicon — a queue can stop after any record, so every intermediate
    state has to be safe, not only the last one. Read-only (CMD_READ with
    EN_SW_OVERRIDE cleared and restored). Returns an error string or None;
    a failed or unstable read is an error."""
    err = _remapper_gate(rd, wr, records)
    if err:
        return err
    ff = [r for r in records if r.get("kind", "ff") == "ff"]
    if not ff:
        return None
    try:
        en_sw = rd(EN_SW_OVERRIDE)
        if en_sw != 0:
            wr(EN_SW_OVERRIDE, 0)
            time.sleep(0.05)
        try:
            pool = _ff_pool_certified(rd, wr)
        finally:
            if en_sw != 0:
                wr(EN_SW_OVERRIDE, en_sw)
                time.sleep(0.05)
        for rec in ff:
            row, value = rec["row"], rec["value"]
            rows = [row]
            if rec.get("mirror"):
                rows.append(row + 1 if row % 2 == 0 else row - 1)
            for r in rows:
                gate = _ff_plane_gate(pool, {r}, value, rd)
                if gate["blocking"]:
                    return f"plane gate: row {r} " + gate["reason"]
                pool[r] = value
    except Exception as e:
        return f"plane gate: cannot verify the queue — {e}"
    return None


def _haz_effect(key, base, cdata, tag):
    """Hazard effect line: label + per-field decode for EVERY field the
    partial's block carries (not just the headline one)."""
    label = ff_block_label(*key) or FF_BLOCK_NAMES.get(key)
    eff = ff_mask_effect(key, base, cdata)
    head = (f"{label} data 0x{base:04X} → 0x{cdata:04X}" if label
            else f"chain{key[0]}·block{key[1]} data "
                 f"0x{base:04X} → 0x{cdata:04X}")
    return head + (f" ({eff})" if eff else "") + f" · {tag}"


def _ff_hazards(pool, row, before, delta, value):
    """Partial-landing analysis for a record burned at `row`: if only a
    SUBSET of the delta bits latch, the row holds a DIFFERENT record —
    and last-wins makes that partial authoritative for its key (a partial
    at the burned row beats every EARLIER record). Classify every
    non-empty proper subset against the INTENT:
      BENIGN = same (chain, block) key as the intent and its data equals
               the intent's data (same mask either way);
      HAZARD = data differs from the intent AND the partial would win
               (no same-key pool record strictly after the burned row);
      INERT  = key unused, or a later record wins regardless (no effect).
    Effect strings are relative to the burned row's EFFECTIVE winner —
    the last same-key record strictly before the burned row (the burned
    row's own before word is overwritten, so never the baseline) — with
    the baseline stated in the text. Enumeration is capped
    (popcount(delta) > FF_SUBSET_CAP skips it — 2^n subsets is not worth
    freezing the request)."""
    n = bin(delta).count("1")
    if n > FF_SUBSET_CAP:
        return {"skipped": f"too many subsets (popcount {n} > "
                           f"{FF_SUBSET_CAP})", "row": row, "hazards": [],
                "benign": 0, "inert": 0}
    bits = [b for b in range(32) if (delta >> b) & 1]
    ikey = ff_key(value)
    idata = (value >> 16) & 0xFFFF

    def _same_key(rows_after):
        """pool rows holding the intent's key, optionally strictly after
        the burned row (the burned row's own before word is overwritten
        by the landing, so it never counts)."""
        return [r for r, w in sorted(pool.items())
                if ff_key(w) == ikey and r != row
                and (not rows_after or r > row)]

    later = set(_same_key(True))
    earlier = _same_key(False)
    hazards, benign, inert = [], 0, 0
    for m in range(1, 1 << n):
        sub = sum(1 << bits[i] for i in range(n) if (m >> i) & 1)
        if sub == delta:
            continue                        # the full landing is the intent
        cand = before | sub
        key = ff_key(cand)
        cdata = (cand >> 16) & 0xFFFF
        if key == ikey:
            if cdata == idata:
                benign += 1                 # same mask either way
            elif later:
                inert += 1                  # a later record wins regardless
            else:
                brow = earlier[-1] if earlier else None
                base = (pool[brow] >> 16) & 0xFFFF if brow is not None else 0
                tag = f"baseline winner row {brow}" if brow is not None \
                    else "baseline blank (no earlier record)"
                hazards.append({
                    "row": row, "subset": sub, "word": cand,
                    "decode": ff_decode(cand),
                    "effect": _haz_effect(key, base, cdata, tag)})
        else:
            # the partial decodes to a DIFFERENT key: inert unless it
            # would win that key's slot and change its effective data
            live = [r for r, w in sorted(pool.items())
                    if ff_key(w) == key and r != row]
            if not live or any(r > row for r in live):
                inert += 1
            else:
                brow = live[-1]
                base = (pool[brow] >> 16) & 0xFFFF
                if cdata == base:
                    benign += 1             # same data for that key anyway
                    continue
                tag = f"baseline winner row {brow}"
                hazards.append({
                    "row": row, "subset": sub, "word": cand,
                    "decode": ff_decode(cand),
                    "effect": _haz_effect(key, base, cdata, tag)})
    return {"skipped": None, "row": row, "hazards": hazards,
            "benign": benign, "inert": inert}


def _raise_write(off, val):
    raise RuntimeError(f"preview write refused: 0x{off:05X} = 0x{val:08X}")


def rir_decode(value):
    """Decode a 32-bit word as an RIR record — the encoding in effect while
    DEBUGCTRL bit1 (RWL) is 1: enabled = v&1, data = (v>>1)&1,
    abs_bit = (v>>2)&0x3FFF, row = abs_bit//32, bit = abs_bit%32. Under
    RWL=0 the same word is an FF record (data16<<16 | offset10<<6 | chain5)
    and the console burns with RWL=0 — so this decode is a HAZARD WARNING
    covering stuck-RWL states, never a blocking gate. Rows 0-7 are the
    DIS_PROGRAM/DSOV control region: a mis-macro write there is catastrophic.
    Pure decode, no card access. [The Lab / allspark provenance]"""
    enabled = value & 1
    abs_bit = (value >> 2) & 0x3FFF
    row = abs_bit // 32
    return {"rir_enabled": bool(enabled),
            "rir_data": (value >> 1) & 1,
            "rir_row": row,
            "rir_bit": abs_bit % 32,
            "rir_targets_control_rows_0_7": bool(enabled) and row <= 7,
            "rir_layout_warning": bool(enabled) and row <= 7,
            "source": ALLSPARK_TAG}


def burn_preview(rd, row, value, mirror):
    """Read-only burn preview — ga100_burn's default preview mode, inside
    the console. `rd` is a read-only card handle (callable reads + .wr
    restricted to the CMD_READ controller path; a plain function gets a
    wr that RAISES on any call, so preview structurally cannot write).
    Never SENSE, never arm, no token: CMD_READ works outside a Goldilocks
    window (gated by FUSECTRL_PLM, not EFP), so this runs on a cold card.
    Returns {verdict, rows[], collisions, hazards, predicted, window_ok,
    arm_pending, journal_uncertain, ...}."""
    wr = getattr(rd, "wr", None) or _raise_write
    rows = [row]
    if mirror:
        rows.append(row + 1 if row % 2 == 0 else row - 1)
    en_sw = rd(EN_SW_OVERRIDE)
    if en_sw != 0:                          # EN cleared for reads, restored
        wr(EN_SW_OVERRIDE, 0)
        time.sleep(0.05)
    try:
        pool = _ff_pool_certified(rd, wr)
        befores = {r: read_row_via(rd, wr, r) for r in rows}
    finally:
        if en_sw != 0:
            wr(EN_SW_OVERRIDE, en_sw)
            time.sleep(0.05)
    key = ff_key(value)
    collisions = _ff_collisions(pool, key, set(rows))
    # Two-step executor semantics (mirrors burn_execute, operator-proven):
    # FF records land as step A (word with chain bits cleared — chain=0
    # is NULL, ignored by the fuse walk, so a partial landing is INERT)
    # verified, then step B (chain bits only) verified.
    chain = value & 0x1F
    row_entries = []
    for r in rows:
        before = befores[r]
        delta = value & ~before & 0xFFFFFFFF
        if before == value:
            rv = "ALREADY BURNED"
        elif before & ~value & 0xFFFFFFFF:
            rv = "IMPOSSIBLE"               # bits would clear — OTP cannot
        elif collisions["last_wins"].startswith("LOSE"):
            rv = "WILL BE INERT"            # a later record already wins
        else:
            rv = "SAFE TO BURN"
        entry = {"row": r, "before": before, "delta": delta,
                 "after": value, "row_verdict": rv,
                 "decode_before": ff_decode_if(r, before),
                 "decode_after": ff_decode_if(r, value)}
        if chain:
            inert_word = value & ~0x1F
            after_a = before | (inert_word & ~before & 0xFFFFFFFF)
            entry["two_step"] = {
                "step_a_word": inert_word,
                "step_a_delta": inert_word & ~before & 0xFFFFFFFF,
                "step_b_delta": chain & ~after_a & 0xFFFFFFFF,
                "note": "two-step: inert chain=0 word first, verified, "
                        "then chain bits arm the record"}
        row_entries.append(entry)
    rvs = [e["row_verdict"] for e in row_entries]
    if "IMPOSSIBLE" in rvs:
        verdict = "IMPOSSIBLE"
    elif "WILL BE INERT" in rvs:
        verdict = "WILL BE INERT"
    elif all(v == "ALREADY BURNED" for v in rvs):
        verdict = "ALREADY BURNED"
    else:
        verdict = "SAFE TO BURN"
    # PLANE GATE: the record's data word feeds EVERY logical field that
    # overlaps its block (block 8 = GPC_DISABLE + FBPA tail). Rebuild each
    # touched plane with the record applied and refuse when it newly
    # enables a unit the card's own DEFECTIVE readout calls dead — the
    # Nov-24 -EIO brick mechanism. An inert record (loses last-wins) has
    # no effect on any plane, so the gate only bites when the record wins.
    plane = _ff_plane_gate(pool, set(rows), value, rd)
    if plane["blocking"] and verdict == "SAFE TO BURN":
        verdict = "REFUSED"
    # V11-G5: hazard-analyze EVERY burn row (the mirror's own before,
    # hence its own delta, can differ) and merge worst-of: the union of
    # each row's hazards feeds the panel banner.
    hazards = {"skipped": None, "hazards": [], "benign": 0, "inert": 0}
    for e in row_entries:
        hz = _ff_hazards(pool, e["row"], e["before"], e["delta"], value)
        if hz["skipped"] and not hazards["skipped"]:
            hazards["skipped"] = f"row {e['row']}: {hz['skipped']}"
        hazards["hazards"].extend(hz["hazards"])
        hazards["benign"] += hz["benign"]
        hazards["inert"] += hz["inert"]
    if chain:
        # The enumeration above assumes ONE write of the full delta. The
        # executor burns two-step, so the residual partial after step A
        # always has chain=0 — ignored by the fuse walk (inert); the
        # chain-armed-with-missing-data subsets listed above cannot arm.
        hazards["two_step_note"] = (
            "burned two-step (inert chain=0 word verified, then chain "
            "bits only): a partial step-A landing stays chain=0 and is "
            "ignored by the fuse walk — the chain-armed partial-landing "
            "hazards above cannot arm")
    predicted = None
    label = ff_block_label(*key) or FF_BLOCK_NAMES.get(key)
    if label:
        winners = [r for r in pool if ff_key(pool[r]) == key and r not in rows]
        if winners:
            cur = pool[max(winners)] >> 16
            eff = ff_mask_effect(key, cur, value >> 16)
            predicted = (f"{label} data 0x{cur:04X} → "
                         f"0x{(value >> 16) & 0xFFFF:04X}"
                         + (f" ({eff})" if eff else ""))
        else:
            eff = ff_mask_effect(key, 0, value >> 16)
            predicted = (f"{label}: new record — data "
                         f"0x{(value >> 16) & 0xFFFF:04X}"
                         + (f" ({eff})" if eff else ""))
        predicted += " · STATUS_OPT_* shadows update only after power cycle"
    if plane["blocking"]:
        predicted = ((predicted + " · ") if predicted else "") \
            + "⚠ PLANE GATE: " + plane["reason"]
    window_ok, window_checks = burn_window(rd, plm_cmd_bits=True)
    arm_pending = [{"name": n, "value": rd(o), "want": w, "ok": None,
                    "note": "auto-armed at burn via SENSE_CTRL"}
                   for n, o, w in ARM_PENDING]
    return {"verdict": verdict, "rows": row_entries,
            "collisions": collisions, "hazards": hazards,
            "plane": plane,
            "two_layout": rir_decode(value),   # warning only, never a gate
            "predicted": predicted,
            "window_ok": window_ok, "window_checks": window_checks,
            "arm_pending": arm_pending,
            "journal_uncertain": journal_uncertain(_journal_path()),
            "row": row, "value": value, "mirror": mirror,
            "read_only": True,
            "ts": datetime.now().isoformat(timespec="seconds")}


def burn_after_state(rd, wr, row, value):
    """Post-burn visibility (predicted-vs-actual): re-read the burned row
    and re-run the last-wins collision scan against the updated pool."""
    pool = _ff_pool(rd, wr)
    col = _ff_collisions(pool, ff_key(value), {row})
    return {"row": row, "readback": read_row_via(rd, wr, row),
            "collisions": col["records"], "last_wins": col["last_wins"]}


def _state_file(name):
    return os.path.join(CFG["state_dir"], name)


def _save_state(name, obj):
    try:
        with open(_state_file(name), "w") as f:
            json.dump(obj, f, default=str)
    except OSError:
        pass


def _load_state(name):
    try:
        with open(_state_file(name)) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def burn_preview_api(body):
    """POST /api/burn/preview — same body as /api/burn minus token/confirm.
    READ-ONLY: works outside any window, on a cold card, and in mock mode
    (read-only over the mock rows). Stores the preview as last-preview.json
    so the UI can show predicted-vs-actual after a real burn."""
    bdf, err = resolve_target(body.get("bdf"))
    if bdf is None:
        return {"error": err}
    try:
        row = int(body["row"])
        value = int(str(body["value"]), 0)
    except (KeyError, ValueError, TypeError):
        return {"error": "row/value required (int / 0x-hex)"}
    if not (0 <= row <= 487) or not (0 <= value <= 0xFFFFFFFF):
        return {"error": "row out of range or value not 32-bit"}
    mirror = bool(body.get("mirror"))
    if CFG["mock"]:
        try:
            with open(CFG["mock"]) as f:
                mj = json.load(f)
        except Exception as e:
            return {"error": f"mock read failed: {e}"}
        rep = burn_preview(_mock_reader(mj), row, value, mirror)
        rep["bdf"] = bdf
        # identity + plan hash on the stored preview (evidence 122 A4):
        # a preview vouches ONLY for the chip it was taken on, and only
        # within the age window — reader side is preview_validity()
        s, _src = card_serial(bdf)
        rep["serial"] = s
        rep["chip"] = chip_key(mj.get("rows") or {})
        rep["plan_hash"] = preview_plan_hash(
            row, value, mirror, _preview_before(rep))
        rep["ts"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        _save_state("last-preview.json", rep)
        return rep
    if not card_lock.acquire(timeout=1.0):
        return {"error": "card busy"}
    try:
        with Bar0(bdf) as bar:
            open_fusectrl(bar.rd32, bar.wr32)
            rep = burn_preview(ReadOnlyFuse(bar.rd32, bar.wr32),
                               row, value, mirror)
            chip = _chip_key_via_macro(bar.rd32, bar.wr32)
        rep["bdf"] = bdf
        s, _src = card_serial(bdf)
        rep["serial"] = s
        rep["chip"] = chip
        rep["plan_hash"] = preview_plan_hash(
            row, value, mirror, _preview_before(rep))
        rep["ts"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        _save_state("last-preview.json", rep)
        return rep
    except RuntimeError as e:
        return {"error": f"cannot preview: {e}"}
    finally:
        card_lock.release()


def _preview_before(rep):
    """The previewed row's before-word (first row entry), None when the
    preview carries no row entries."""
    for e in (rep.get("rows") or []):
        if e.get("before") is not None:
            return e["before"]
    return None


def preview_plan_hash(row, value, mirror, before_word):
    """Canonical hash of the previewed plan (evidence 122 A4):
    sha256 over json [[row,…],[value,…],[mirror,…],[before,…]] -> 16 hex.
    Callers that hold a request body recompute it and compare against the
    stored preview's plan_hash — a mismatch means 'plan changed, re-run
    preview', never a silent re-use of the stored verdict."""
    canon = json.dumps([["row", int(row)], ["value", int(value)],
                        ["mirror", bool(mirror)],
                        ["before", before_word]],
                       separators=(",", ":"), default=str)
    return hashlib.sha256(canon.encode()).hexdigest()[:16]


def preview_validity(rep, live_chip, live_serial, now=None,
                     max_age_s=None):
    """(True, 'fresh') | (False, 'stale/foreign — re-run preview (<why>)')
    (evidence 122 A4). A stored preview vouches for a burn only while:
      * FOREIGN: rep['chip'] set and != live_chip  (or set while the live
        chip cannot be read — refuse on unknown);
      * FOREIGN (secondary): rep['chip'] unset but rep['serial'] differs
        from the live serial;
      * STALE: age(ts→now) > CFG['preview_max_age_s'] (default 86400);
        ts must be tz-aware — a legacy naive ts is stale by definition;
      * UNVERIFIABLE: rep lacks chip AND serial AND plan_hash (a legacy
        file): unattributed legacy preview, never replayed as SAFE.
    plan_hash re-check is done by callers holding the request body
    (preview_plan_hash): mismatch = 'plan changed — re-run preview'."""
    if not isinstance(rep, dict):
        return False, "no stored preview"
    if max_age_s is None:
        max_age_s = CFG.get("preview_max_age_s", 86400)
    rp_chip = rep.get("chip")
    rp_ser = rep.get("serial")
    rp_ph = rep.get("plan_hash")
    if rp_chip is not None:
        if not live_chip:
            return False, ("stale/foreign — re-run preview (preview chip "
                           "key present but the live chip is unreadable — "
                           "cannot prove same card)")
        if rp_chip != live_chip:
            return False, ("stale/foreign — re-run preview (chip mismatch: "
                           f"preview {rp_chip} vs live {live_chip})")
    elif rp_ser is not None and live_serial is not None \
            and str(rp_ser) != str(live_serial):
        return False, ("stale/foreign — re-run preview (serial mismatch: "
                       f"preview {rp_ser} vs live {live_serial})")
    if rp_chip is None and rp_ser is None and rp_ph is None:
        return False, ("stale/foreign — re-run preview (unattributed "
                       "legacy preview: no chip key, no serial, no plan "
                       "hash)")
    ts = rep.get("ts")
    if ts:
        try:
            t = datetime.fromisoformat(str(ts))
        except ValueError:
            return False, f"stale/foreign — re-run preview (unparsable ts {ts!r})"
        if t.tzinfo is None:
            return False, ("stale/foreign — re-run preview (legacy preview"
                           f" without timezone, ts {str(ts)[:10]})")
        if now is None:
            now = datetime.now(timezone.utc)
        if (now - t).total_seconds() > max_age_s:
            return False, ("stale/foreign — re-run preview (plan from "
                           f"{str(ts)[:10]} is over the validity window)")
    else:
        return False, "stale/foreign — re-run preview (no ts in preview)"
    return True, "fresh"


def live_identity(bdf=None):
    """(chip, serial) best-effort for preview validity checks (task-129
    owner-scope rule, inventory 130 row 12): the witness is read at the
    SELECTED bdf (the UI's GPU selector), never at the hardcoded config
    slot — a check made for the card in the config slot must not vouch
    for a burn aimed at another slot. Serial from the live STATE first,
    a card read second."""
    with state_lock:
        ser = STATE.get("serial")
    chip = None
    try:
        rows, _err = read_die_id(_target_bdf(bdf) or CFG["bdf"])
        chip = chip_key(rows) if rows else None
    except Exception:
        chip = None
    if not ser:
        try:
            tb = _target_bdf(bdf)
            if tb:
                ser = card_serial(tb)[0]
        except Exception:
            ser = None
    return chip, ser


def burn_check(row, value, mirror, bdf=None):
    """Dry check: current row value, purity, live burn-window verdict.
    Read-only — never SENSE, never a fuse write. Arm bits (EFP, PROGRAM_DIS,
    SBFE, WDATA_SECURE, FUSEWDATA_PLM) are reported as arm_pending (ok=None):
    they open at burn time via arm_window and must not block the check."""
    if CFG["mock"]:
        return {"error": "burn check needs a live card — run the console without --mock"}
    bdf, err = resolve_target(bdf)
    if bdf is None:
        return {"error": err}
    # identity status (informational here — arm and burn ENFORCE it):
    # run before ff_layout, both take card_lock themselves, never nested
    idgate = die_id_gate(bdf)
    layout = ff_layout(bdf)          # own card_lock pass — scan the FF region
    if "error" in layout:
        return {"error": "FF region scan failed: " + layout["error"]}
    if not card_lock.acquire(timeout=1.0):
        return {"error": "card busy"}
    try:
        bar = fd.Bar(bdf)
        try:
            rd, wr = bar.rd, bar.wr
            open_fusectrl(rd, wr)
            en_sw = rd(EN_SW_OVERRIDE)
            if en_sw != 0:
                wr(EN_SW_OVERRIDE, 0)
                time.sleep(0.05)
            try:
                cur = read_row_via(rd, wr, row)
                pool = _ff_pool_certified(rd, wr)
            finally:
                if en_sw != 0:
                    wr(EN_SW_OVERRIDE, en_sw)
                    time.sleep(0.05)
            ok, checks = burn_window(rd)   # READ-ONLY: never SENSE, never write
            arm_pending = [{"name": n, "value": rd(o), "want": w, "ok": None,
                            "note": "auto-armed at burn via SENSE_CTRL"}
                           for n, o, w in ARM_PENDING]
            pure = (value & cur) == cur and value != cur
            rows = [row]
            if mirror:
                rows.append(row + 1 if row % 2 == 0 else row - 1)
            issues = ff_policy(layout, row, mirror, value)
            policy = {"ok": not issues, "issues": issues, "layout": layout}
            plane = _ff_plane_gate(pool, set(rows), value, rd)
            note = "burn window closed (see red checks); " \
                   "use the campaign burn-on-goldilocks mode"
            if ok:
                note = "burn window OPEN — EFP/WDATA_PLM read 0 statically but " \
                       "are auto-armed at burn via SENSE_CTRL (amber rows)"
            if not idgate.get("ok"):
                note = "IDENTITY: " + idgate.get("error", "failed") + " — " + note
            if plane["blocking"]:
                note = "PLANE GATE: " + plane["reason"] + " — " + note
            elif policy["issues"]:
                note = "PLACEMENT POLICY: " + "; ".join(policy["issues"])
            elif not (222 <= row <= 487):
                note = ("⚠ row outside the FF record region (222–487) — "
                        "burning record-format values in the main array / FPF "
                        "region has bricked cards. " + note)
            return {"row": row, "current": cur, "value": value, "bdf": bdf,
                    "pure_0to1": pure, "window_ok": ok,
                    "guards_ok": ok, "guards": checks,
                    "arm_pending": arm_pending,
                    "two_layout": rir_decode(value),  # warning only, never a gate
                    "policy": policy, "plane": plane, "die_id": idgate,
                    "rows_to_burn": rows, "note": note}
        finally:
            bar.close()
    except Exception as e:
        return {"error": str(e)}
    finally:
        card_lock.release()


def burn_api(body):
    """Standalone burn — only works inside a live Goldilocks window.
    With multiple GPUs on the host, the target must currently be in the
    Goldilocks state (guards enforce this; /api/gpus reports it)."""
    # task 182 G3 (177 §2): SS0/SS1 macro rows refuse the single-row path
    # outright — a 4-row tuple cannot burn atomically across four arm
    # tokens (GPU2 burned it as one campaign tail), so the burn queue is
    # the only path. Placed BEFORE the mock gate so the refusal is the
    # policy answer in every mode (it performs no write on any path);
    # malformed input falls through to the normal parse errors below.
    if str(body.get("kind", "ff")) == "iff":
        try:
            if int(body["row"]) in IFF_MACRO_ROWS:
                return {"error": "SS0/SS1 macro rows burn only as the "
                        "complete 4-record tuple via the burn queue — a "
                        "lone header starts the IFF stream on a broken "
                        "command"}
        except (KeyError, TypeError, ValueError):
            pass
    if CFG["mock"]:
        return {"error": "burn not available in mock mode"}
    bdf, err = resolve_target(body.get("bdf"))
    if bdf is None:
        return {"error": err}
    try:
        row = int(body["row"])
        value = int(str(body["value"]), 0)
        old = int(str(body.get("old", "0")), 0)
    except (KeyError, ValueError, TypeError):
        return {"error": "row/value/old required (int / 0x-hex)"}
    if not (0 <= row <= 487) or not (0 <= value <= 0xFFFFFFFF):
        return {"error": "row out of range or value not 32-bit"}
    if not (value & old) == old or value == old:
        return {"error": "not a pure 0->1 transition (new must be a superset of old)"}
    kind = str(body.get("kind", "ff"))
    if kind not in ("ff", "direct", "iff"):
        return {"error": f"unknown record kind {kind!r}"}
    confirm = bool(body.get("confirm"))
    token = body.get("token")
    if confirm and not (token and ARM["token"] == token and
                        time.time() < ARM["expires"]):
        return {"error": "not armed (or arm token expired) — arm first, 120s TTL"}
    if not confirm:
        return burn_check(row, value, bool(body.get("mirror")), bdf)
    # identity re-check at execution (arm gated it too; the 120s TTL is
    # short but the card is only ever proven at the moment of the write)
    idgate = die_id_gate(bdf, str(body.get("dump") or ""))
    if not idgate.get("ok"):
        return {"error": "identity gate: " + idgate.get("error", "failed")}
    layout = ff_layout(bdf)
    if "error" in layout:
        return {"error": f"cannot scan FF region: {layout['error']}"}
    if kind == "ff":
        issues = ff_policy(layout, row, bool(body.get("mirror")), value)
    elif kind == "direct":
        if not body.get("mirror"):
            return {"error": "direct burns must include the mirror pair "
                    "row (mirror=true) — half-pair burns diverge"}
        partner = row + 1 if row % 2 == 0 else row - 1
        issues = direct_policy(row, value, old, {row, partner})
    else:
        ff_occ = [r for r in (layout.get("occupied_rows") or [])
                  if isinstance(r, int) and 222 <= r <= 487]
        issues = iff_policy(layout, row, value, ff_occ)
    if issues:
        return {"error": f"{kind} placement policy: " + "; ".join(issues),
                "policy": {"ok": False, "issues": issues, "layout": layout}}
    if not card_lock.acquire(timeout=1.0):
        return {"error": "card busy"}
    journal = _journal_path()
    ack = bool(body.get("ack_uncertain"))
    try:
        with Bar0(bdf) as bar:
            open_fusectrl(bar.rd32, bar.wr32)
            ro = ReadOnlyFuse(bar.rd32, bar.wr32)
            if kind == "ff":
                # PLANE GATE re-check at burn time (server-side, never trust
                # the panel's earlier preview): the record's data word feeds
                # every logical field overlapping its block; refuse when it
                # newly enables a unit the card's DEFECTIVE readout calls
                # dead. ack_plane=true is the explicit operator override.
                rows_set = {row}
                if body.get("mirror"):
                    rows_set.add(row + 1 if row % 2 == 0 else row - 1)
                en_sw = ro(EN_SW_OVERRIDE)
                if en_sw != 0:
                    ro.wr(EN_SW_OVERRIDE, 0)
                    time.sleep(0.05)
                try:
                    gate = _ff_plane_gate(_ff_pool_certified(ro, ro.wr),
                                          rows_set, value, ro)
                except RuntimeError as e:
                    return {"error": f"plane gate: cannot verify — {e}"}
                finally:
                    if en_sw != 0:
                        ro.wr(EN_SW_OVERRIDE, en_sw)
                        time.sleep(0.05)
                # ack_plane accepts a KNOWN defect; it cannot vouch for a
                # defect map nobody could read
                if gate["unreadable"] or (gate["blocking"]
                                          and not body.get("ack_plane")):
                    return {"error": "plane gate: " + gate["reason"],
                            "plane": gate}
            if kind == "direct":
                rerr = _remapper_gate(ro, ro.wr, [{"row": row, "value": value, "kind": "direct"}])
                if rerr:
                    return {"error": rerr}
                # razk RCHK: refuse to burn a direct delta bit whose column
                # (or pair-partner column) is targeted by a live RIR repair
                # entry — HBM repair-array collision.
                rgate = rchk_gate(bar.rd32, bar.wr32,
                                  [{"row": row, "value": value, "old": old}])
                if not rgate["ok"]:
                    return {"error": rgate.get("error") or
                            "RCHK: a live RIR repair entry targets a "
                            "protected column of a direct delta bit",
                            "rchk": rgate}
            rep = burn_execute(bar.rd32, bar.wr32, row, value, old, bdf=bdf,
                               journal=journal, ack_uncertain=ack, kind=kind,
                               pass_no=body.get("pass"),
                               boot_id=body.get("boot_id"))
            if rep.get("journal_uncertain"):
                rep["error"] = ("uncertain burn state — resolve journal; "
                                "re-send with ack_uncertain=true to proceed")
            ok_res = ("VERIFY OK", "ALREADY BURNED")
            if rep.get("result") in ok_res and body.get("mirror"):
                mrow = row + 1 if row % 2 == 0 else row - 1
                rep["mirror"] = burn_execute(bar.rd32, bar.wr32, mrow, value,
                                             old, bdf=bdf, journal=journal,
                                             ack_uncertain=ack, kind=kind,
                                             pass_no=body.get("pass"),
                                             boot_id=body.get("boot_id"))
                if rep["mirror"].get("journal_uncertain"):
                    rep["mirror"]["error"] = ("uncertain burn state — resolve "
                                              "journal; re-send with "
                                              "ack_uncertain=true to proceed")
                # M4: a mirror pair is a 2-record burn — verify the whole
                # burned image twice before claiming success (ref final check)
                if rep["mirror"].get("result") in ok_res:
                    if not burn_image_verify(bar.rd32, bar.wr32,
                                             [(row, value), (mrow, value)]):
                        rep["result"] = "IMAGE VERIFY FAILED"
            rep["bdf"] = bdf
            _save_state("last-burn.json", rep)   # predicted-vs-actual store
            return rep
    finally:
        card_lock.release()


def mock_gpu_state(d=None):
    """Goldilocks approximation from the mock status registers — same
    4-check shape as gpu_state (fpf is always readable in mock)."""
    if d is None:
        try:
            with open(CFG["mock"]) as f:
                d = json.load(f)
        except Exception:
            d = {}
    s = d.get("status", {})
    dsov = (s.get("DSOV") if isinstance(s.get("DSOV"), int) else 1) & 1
    crc = s.get("CRC_STATUS") == 0x55
    priv = s.get("PRIV_MASK") == 0xFFFFFFFF
    return {"dsov": dsov, "crc_ok": crc, "priv_open": priv,
            "fpf_readable": True, "goldilocks": dsov == 0 and crc and priv}


def arm_gate_state(bdf):
    """Server-side Goldilocks gate state for /api/arm: the same 4-check
    pure-read approximation as gpu_state()/gpu_list — the authoritative
    8-point burn-window re-check at execution stays separate and
    unchanged."""
    if CFG["mock"]:
        return mock_gpu_state()
    try:
        return gpu_state(bdf)
    except Exception as ex:
        return {"error": str(ex), "goldilocks": False}


def failing_checks(st):
    """Names of the failing pure-read Goldilocks checks in a state dict."""
    bad = []
    if st.get("dsov") != 0:
        bad.append("dsov")
    for name in ("crc_ok", "priv_open", "fpf_readable"):
        if not st.get(name):
            bad.append(name)
    return bad


def arm_api(body):
    if str(body.get("phrase", "")).strip().upper() != "BURN":
        return {"error": 'phrase must be "BURN"'}
    bdf, err = resolve_target(body.get("bdf"))
    if bdf is None:
        return {"error": err}
    st = arm_gate_state(bdf)
    if not st.get("goldilocks"):
        # The Arm button promises Goldilocks gating: refuse the token HERE,
        # not minutes later at the execution guards (which stay the
        # authoritative re-check and are unchanged).
        why = st.get("error") or ", ".join(failing_checks(st))
        return {"error": f"GPU {bdf} is not Goldilocks — failing: {why}"}
    # Identity gate (serial + die-ID vs the source dump): the arm token is
    # the single choke point every burn path passes through, so the
    # wrong-card check lives here and is re-checked at execution.
    gate = die_id_gate(bdf, str(body.get("dump") or ""))
    if not gate.get("ok"):
        return {"error": "identity gate: " + gate.get("error", "failed")}
    ARM["token"] = uuid.uuid4().hex
    ARM["expires"] = time.time() + 120
    return {"token": ARM["token"], "expires_in": 120, "bdf": bdf,
            "checks": st, "die_id": gate,
            "note": "armed for 120s — burns verify the burn window and "
                    "self-arm via SENSE_CTRL at execution"}


# Module-level because the validator's refusal message reads it after the
# map call; index-0 list = mutable slot without globals().
_RETARGET_SKIP = [None]


def _p2p_retarget_map(bdf, snap=None):
    """{row: IffPatch} — the p2p trap-13 retarget as the planner itself
    derives it from the card's CURRENT snapshot (mock dump in --mock mode,
    a fresh read-only capture on hardware). Empty map when the snapshot
    cannot be read or the recipe is refused: retarget queue entries then
    fall through to iff_policy and are refused exactly as before — but
    never silently: the reason is parked in _RETARGET_SKIP and appended
    to the refusal so the reader sees WHY. Only consulted when a queue
    actually carries a non-macro iff entry."""
    try:
        from . import ga100_ff as ff
    except ImportError:
        import ga100_ff as ff
    try:
        if snap is None and CFG["mock"]:
            snap, err = ff_mock_snapshot(ff, bdf)
            if snap is None:
                _RETARGET_SKIP[0] = f"snapshot unreadable: {err}"
                return {}
        elif snap is None:
            last = None
            # Physical multi-pass fuse agreement is known-flaky when no
            # goldilocks frame is actively held (the reference tools doc
            # 1-2 % bad reads; owner E2E 2026-12-11 hit exactly this and
            # got blamed on "macro slots"). One bounded retry; a true
            # refusal still fails closed — but never on a single wobble.
            for attempt in (1, 2):
                if not card_lock.acquire(timeout=3.0):
                    _RETARGET_SKIP[0] = ("card busy — another fuse operation "
                                         "holds the lock")
                    return {}
                try:
                    bar = ff.LinuxBar(bdf)
                    try:
                        snap = ff.capture(bar)
                    finally:
                        try:
                            bar.close()
                        except Exception:
                            pass
                except ff.Refusal as e:
                    last = e
                finally:
                    card_lock.release()
                if snap is not None:
                    break
                if attempt == 1:
                    time.sleep(0.5)
            if snap is None:
                raise (last if last is not None
                       else ff.Refusal("capture failed without a reason"))
        f = ff.p2p_feature(snap)
        patches = getattr(f, "iff_patches", None) or []
        if not patches:
            # the planner itself has no retarget for THIS snapshot: the
            # card is outside the live IFF window, the trap-13 record is
            # missing, or it is not the exact factory pair. Say so — the
            # macro-slots refusal alone is a misleading diagnosis.
            _RETARGET_SKIP[0] = str(f.blocked or
                                    "no trap-13 retarget derivable from "
                                    "the current card snapshot")
            return {}
        _RETARGET_SKIP[0] = None
        return {p.row: p for p in patches}
    except ff.Refusal as e:
        _RETARGET_SKIP[0] = str(e)
        return {}
    except Exception as e:
        _RETARGET_SKIP[0] = f"retarget re-derivation failed: {e!r}"
        return {}


def validate_burn_queue(bdf, records):
    """Batch policy validation shared by glitch_start and check_queue_api:
    burn order (direct rows first, FF in burn_rank order, IFF LAST), per-kind placement
    policy, and the RCHK repair-array gate for direct rows. Returns None
    when the queue is valid, else a precise error dict. READ-ONLY."""
    layout = ff_layout(bdf)
    if "error" in layout:
        return {"error": "cannot scan FF region: " + layout["error"]}
    # proven burn order: FPF option-bit column fuses first, FF records, IFF macros
    # LAST — enforced: no non-iff record may follow an iff record.
    kinds = [r["kind"] for r in records]
    if "iff" in kinds:
        tail = [k for k in kinds[kinds.index("iff"):] if k != "iff"]
        if tail:
            return {"error": "burn order: iff macro records must be the "
                    "LAST records in the queue (burn order: direct rows "
                    "first, FF records next, IFF last)"}
    try:
        from . import ga100_ff as ff
    except ImportError:
        import ga100_ff as ff
    order_err = ff.burn_order_error(
        [r["value"] for r in records if r["kind"] == "ff"])
    if order_err:
        return {"error": order_err + " — reload the page and add the plan again"}
    ff_rows = [r["row"] for r in records if r["kind"] == "ff"]
    direct_rows = {r["row"] for r in records if r["kind"] == "direct"}
    # task 207: a CLEAR duplicate-row refusal for FF records, ahead of the
    # opaque row-preview. The plan never assigns a row twice; two FF records
    # targeting one row means the queue was composed blind — classically a
    # rebrand pair planned against the live dump (which still reads the
    # queued-but-unburned rows blank) landing on rows the session queue
    # already holds. Refuse here with an actionable message naming the first
    # offending row, instead of letting check_queue's last-wins-collision
    # backstop surface it as a cryptic "row preview failed". The preview
    # collision check stays in place as the backstop for every other kind.
    _ff_row_seen = set()
    for _rec in records:
        if _rec["kind"] != "ff":
            continue
        if _rec["row"] in _ff_row_seen:
            return {"error": f"two queue records target row {_rec['row']} — "
                    "the plan never assigns a row twice; re-run Check the plan"}
        _ff_row_seen.add(_rec["row"])
    # One record per (chain, block): the last one wins, so a second record
    # wastes a row and can quietly undo the first (a typed device ID used to
    # lose to the plan's A100 ID, and Check passed it).
    _ff_block_seen = {}
    for _rec in records:
        if _rec["kind"] != "ff":
            continue
        _key = (_rec["value"] & 31, (_rec["value"] >> 6) & 1023)
        _prev = _ff_block_seen.get(_key)
        # a mirror pair is the same word on the partner row: one change
        if _prev is not None and _prev != (_rec["value"], _rec["row"] ^ 1):
            if _key in ((2, 37), (2, 38)):
                return {"error": "the queue sets the device ID twice — remove "
                        "one of the two IDs, then run Check again"}
            return {"error": f"two queue records change the same setting (chain "
                    f"{_key[0]}, block {_key[1]}) and only the last would count — "
                    "remove one of them, then run Check again"}
        _ff_block_seen[_key] = (_rec["value"], _rec["row"])
    # An iff entry OUTSIDE the macro slots is only ever a p2p trap-13
    # retarget — an existing IFF-stream row reworked in place. Accepted
    # iff it matches the server-recomputed patch exactly (same row, same
    # before, same after, pure 0->1); anything else keeps hitting the
    # macro policy below and is refused.
    # FINDING 1-A (review 62): a retarget is ONE atomic recipe — header
    # row + data row (FINDING 1-B: only ever as kind "iff", the one kind
    # glitch_start executes). An entry is an allowlist CANDIDATE iff it
    # matches a derived patch row exactly; before ANY candidate is
    # accepted the FULL derived patch set must be covered by queue
    # entries (every row, exact before/after, no extras). Burning half a
    # pair is one-way: the leftover combination matches neither the
    # factory recipe nor the retargeted one, so p2p_feature() blocks the
    # card forever with a fuse already spent — safety, not policy.
    retargets = {}
    if any(r["kind"] == "iff" and r["row"] not in IFF_MACRO_ROWS
           for r in records):
        retargets = _p2p_retarget_map(bdf)
    retarget_seen = {}
    for rec in records:
        if rec["kind"] == "ff":
            issues = ff_policy(layout, rec["row"], False, rec["value"])
        elif rec["kind"] == "direct":
            issues = direct_policy(rec["row"], rec["value"], rec["old"],
                                   direct_rows)
        elif (rec["kind"] == "iff" and rec["row"] not in IFF_MACRO_ROWS
              and not retargets and _RETARGET_SKIP[0]):
            return {"error": f"iff placement policy: row {rec['row']} is a "
                    "p2p retarget but the retarget could not be re-derived "
                    "from the card right now — " + _RETARGET_SKIP[0] +
                    " — nothing was changed; fix that, then run "
                    "Check the plan again"}
        elif (rec["kind"] == "iff" and rec["row"] not in IFF_MACRO_ROWS
              and (p := retargets.get(rec["row"])) is not None
              and rec["value"] == p.after
              and (not rec["old"] or rec["old"] == p.before)):
            # old==0 means the client COULD NOT read the row (IFF window
            # rows 488-511 are unreadable on a cold boot — the owner's
            # 11:57 E2E proved demanding old==before here was unsatisfiable
            # from the GUI). The card's truth is the fresh capture the patch
            # was derived from, not the client echo; a NON-ZERO stale old is
            # still refused (client saw a different card than we re-read).
            # The true retarget IS a strict bit-addition (reference
            # ga100_ff.py: 0x0122637D->0x013AFFFD, 8->0xFFFFFFFF — both
            # monotonic), but monotonicity is NOT the safety property:
            # the exact planner-derived (before, after) match below is
            # strictly stronger, so the old bit-set guard was redundant,
            # not load-bearing. Safety: exact planner-derived pair +
            # complete pair below + iff-last above.
            retarget_seen[rec["row"]] = p
            issues = []
        else:
            issues = iff_policy(layout, rec["row"], rec["value"], ff_rows)
        if issues:
            return {"error": f"{rec['kind']} placement policy: "
                    + "; ".join(issues)}
    # task 182 G2: iff macro entries burn ONLY as the complete four-word
    # tuple (484-487, exact words) — a lone header or a value pair without
    # its headers would start the IFF stream on a broken WRITE_DW, one-way
    # like the half-burned p2p pair (mirrors the complete-pair rule below;
    # 177 §G2). The per-record loop above already refused wrong macro
    # words (G1); this rule closes the completeness hole it cannot see.
    macro = {r["row"]: r["value"] for r in records
             if r["kind"] == "iff" and r["row"] in IFF_MACRO_ROWS}
    if macro and macro != dict(SS01_ROWS):
        return {"error": "iff macro records must burn as the complete "
                "SS0/SS1 tuple (484-487, exact words)"}
    if retarget_seen and set(retarget_seen) != set(retargets):
        return {"error": "iff placement policy: retarget must be burned "
                "as its complete pair (header+data)"}
    if direct_rows:
        # RCHK: a live RIR repair entry must not target a protected
        # column of any direct delta bit (HBM repair-array collision).
        # Executor context: DEBUGCTRL=2 RIR read, restored.
        try:
            if CFG["mock"]:
                with open(CFG["mock"]) as f:
                    mj = json.load(f)
                mr = MockFuseReader(mj.get("rows", {}), mj.get("status", {}))
                gate = rchk_gate(mr, mr.wr,
                                 [r for r in records if r["kind"] == "direct"])
            else:
                if not card_lock.acquire(timeout=3.0):
                    return {"error": "card busy — another fuse operation "
                                     "holds the lock; try again"}
                try:
                    with Bar0(bdf) as bar:
                        gate = rchk_gate(bar.rd32, bar.wr32,
                                         [r for r in records
                                          if r["kind"] == "direct"])
                finally:
                    card_lock.release()
        except Exception as e:
            return {"error": f"RCHK: cannot read the RIR array: {e} — "
                    "refusing direct burns blind"}
        if not gate["ok"]:
            return {"error": gate.get("error") or
                    "RCHK: a live RIR repair entry targets a protected "
                    "column of a direct delta bit", "rchk": gate}
    return None


# ------------------------------------------------------------------ preview gate
# The proven GPU2 burn tool cannot execute without a passing PREVIEW of the
# exact same signed plan (default mode previews and stops; --execute then
# demands the typed answer). The console mirror: /api/burn/check_queue runs
# the full read-only validation and records a fingerprint of the EXACT
# queue; queue_start refuses unless that fingerprint passed within
# CHECK_FRESH_S. Editing the queue changes the fingerprint -> re-check.
CHECK_FRESH_S = 300
LAST_CHECK: dict = {"fingerprint": None, "ok": False, "bdf": None, "t": 0.0}
_last_check_lock = threading.Lock()


def burn_history_api(bdf=None, chip=None):
    """GET /api/burn/history — fsync'd verified burns from the journal.
    The queue's prune source of record: a (row, word) that appears here
    was read-back verified, so it can leave the queue even after a page
    reload or server restart wiped the live campaign state.

    Chip attribution (evidence 122 A1 §8): with ?chip= the answer is
    EXACT — only events stamped with that chip key. Events without a chip
    key are flagged 'unattributed': true — legacy events no longer
    'match any card on the same bdf' and must never prune a
    chip-attributed queue without the client acknowledging that they are
    unattributed.

    Task-129 owner-scope rule (inventory 130 row 8, doctrine item 5):
    with ?chip= the KEYLESS legacy events no longer ride along in
    `events` at all — they are returned separately as
    `legacy_events` (same shape, always `unattributed: true`), the one
    server-side channel the client may only render inside an
    explicitly-labelled 'other cards in this slot' group. The
    chip-less modes are unchanged: no query keeps the bench-wide view
    (legacy events inline, flagged), ?bdf= keeps the slot view but
    likewise splits serial-less events out to `legacy_events` — a
    serial-less event matches NOTHING, it must never look like every
    card in the slot."""
    out = []
    legacy = []
    old = {}            # (slot, row) -> word before its first command
    try:
        with open(_journal_path()) as f:
            for line in f:
                try:
                    ev = json.loads(line)
                except ValueError:
                    continue
                if ev.get("event") == "command_may_be_issued":
                    old[ev.get("bdf"), ev.get("row")] = ev.get("before")
                if ev.get("event") != "verified":
                    continue
                ev_chip = ev.get("chip")
                if chip is not None:
                    if ev_chip != chip:
                        continue
                elif bdf and ev.get("bdf") and ev["bdf"] != bdf:
                    continue
                if ev.get("word") is None or ev.get("row") is None:
                    continue
                entry = {"row": ev["row"], "word": ev["word"],
                         "ts": ev.get("ts"), "serial": ev.get("serial"),
                         "chip": ev_chip,
                         "unattributed": ev_chip is None}
                entry["_old"] = old.get((ev.get("bdf"), ev["row"]))
                # chip-/bdf-filtered views: a keyless event belongs to no
                # card — it goes to the labelled other-cards channel,
                # never inline (130 rows 8 + 17: name NOTHING inline)
                if ev_chip is None and (chip is not None
                                        or (bdf and ev.get("serial")
                                            is None)):
                    legacy.append(entry)
                else:
                    out.append(entry)
    except OSError:
        return {"events": []}
    cards = {}
    for e in out + legacy:
        cards.setdefault((e["chip"], e["serial"]), []).append(e)
    for events in cards.values():
        # a row written in two steps is logged twice; its last word counts
        info = rowinfo.describe(
            {e["row"]: int(e["word"]) for e in events},
            {e["row"]: e["_old"] for e in events if e["_old"] is not None})
        for e in events:
            e.pop("_old")
            e["about"] = info.get(e["row"])
    res = {"events": out[-3000:]}
    if chip is not None or bdf:
        res["legacy_events"] = legacy[-3000:]
    return res


def queue_fingerprint(bdf, records, chip=None):
    # task-129 owner-scope rule (inventory 130 row 13): the fingerprint
    # binds the CHIP witness too — a check made for one card can never
    # vouch for a queue burned after a swap into the same slot. chip None
    # (no readable witness) keeps the pre-129 bdf|queue binding honest.
    canon = json.dumps(
        [[r["row"], r["value"], r.get("old", 0), r.get("kind", "ff"),
          1 if r.get("mirror") else 0] for r in records],
        separators=(",", ":"))
    return hashlib.sha256(f"{bdf}|{chip or ''}|{canon}"
                          .encode()).hexdigest()


def _int0(v):
    """Parse a record int the way EVERY other burn endpoint does
    (int / 0x-hex string, base 0) — plain int() here 500'd on values
    like '0x80070141' that /api/burn and /api/burn/preview accept."""
    return int(str(v), 0)


def _norm_records(recs):
    """One reading of a queue for BOTH Check and Start. The page's direct
    words can arrive as signed 32-bit numbers (row 6 as -1773142013): Check
    used to convert them and Start did not, so the two fingerprints never
    matched and a plan that passed Check could not be started."""
    out = []
    for rec in recs:
        word = {k: _int0(rec.get(k, 0) if k == "old" else rec[k])
                for k in ("value", "old")}
        if not all(-(1 << 31) <= v < (1 << 32) for v in word.values()):
            raise ValueError("word outside 32 bits")
        out.append({"row": _int0(rec["row"]),
                    "value": word["value"] & 0xFFFFFFFF,
                    "old": word["old"] & 0xFFFFFFFF,
                    "kind": rec.get("kind") or "ff",
                    "mirror": bool(rec.get("mirror"))})
    return out


def _expand_mirrors(records):
    """Copy the queue, expanding each mirrored record to its pair row."""
    expanded = []
    for rec in records:
        item = dict(rec)
        item["mirror"] = False
        expanded.append(item)
        if rec.get("mirror"):
            pair = dict(rec)
            pair["row"] = (rec["row"] + 1 if rec["row"] % 2 == 0
                           else rec["row"] - 1)
            pair["mirror"] = False
            expanded.append(pair)
    return expanded


def check_queue_api(body):
    """POST /api/burn/check_queue — preview mode for the whole queue:
    batch policies + order + RCHK gate + live per-row values, READ-ONLY.
    A PASS is the precondition for queue_start (fingerprint-bound)."""
    recs = body.get("records") or []
    if not recs:
        return {"error": "queue is empty"}
    # task 218 (owner reversal of task 216): the task-216 blanket "any
    # non-macro IFF row is refused before anything else" guard is GONE.
    # The P2P retarget pair is decided by the EXISTING retarget machinery
    # inside validate_burn_queue below (the d5d869f..b958b79-era guards are
    # the single authority): a queue carrying EXACTLY the rows
    # _p2p_retarget_map(bdf) derives (header+data, PLM 0x13AFFC) as a
    # COMPLETE pair — exact planner-derived before/after, iff-only
    # allowlist (FINDING 1-B), old=0 acceptance (b958b79) — passes; a
    # HALF pair (header only / data only) is refused with the bbc6abb
    # reason "retarget must be burned as its complete pair (header+data)";
    # ANY other non-macro IFF row still falls through to iff_policy and is
    # refused there. READ-ONLY throughout — no burn path is touched here.
    target, err = resolve_target(body.get("bdf"))
    if target is None:
        return {"error": err}
    try:
        norm = _norm_records(recs)
    except (KeyError, TypeError, ValueError, AttributeError) as e:
        return {"error": f"bad record in the queue: {e}"}
    full = _expand_mirrors(norm)
    verr = validate_burn_queue(target, full)
    if verr:
        with _last_check_lock:
            LAST_CHECK.update({"fingerprint": None, "ok": False,
                               "bdf": target, "t": time.time()})
        return verr
    rows, seen = [], {}
    try:
        cur_vals = []
        if CFG["mock"]:
            with open(CFG["mock"]) as f:
                mj = json.load(f)
            mr = _mock_reader(mj)
            gate_err = _queue_plane_gate(mr, mr.wr, full)
            for rec in full:
                cur_vals.append(read_row_via(mr, mr.wr, rec["row"]))
        else:
            if not acquire_card(2.0):
                return {"error": "card busy"}
            try:
                with Bar0(target) as bar:
                    ro = ReadOnlyFuse(bar.rd32, bar.wr32)
                    gate_err = _queue_plane_gate(ro, ro.wr, full)
                    for rec in full:
                        cur_vals.append(read_row_via(bar.rd32, bar.wr32,
                                                     rec["row"]))
            finally:
                card_lock.release()
        for rec, cur in zip(full, cur_vals):
            delta = rec["value"] & ~cur & 0xFFFFFFFF
            dup = seen.get(rec["row"])
            rows.append({
                "row": rec["row"], "kind": rec["kind"],
                "current": cur, "target": rec["value"], "delta": delta,
                # a fuse can only be SET: bits already 1 that the target
                # does not carry would need an impossible 1->0 clear
                "impossible": bool(cur & ~rec["value"] & 0xFFFFFFFF),
                "already": cur == rec["value"],
                "collision": dup is not None and dup != rec["value"]})
            seen.setdefault(rec["row"], rec["value"])
    except Exception as e:
        with _last_check_lock:
            LAST_CHECK.update({"fingerprint": None, "ok": False,
                               "bdf": target, "t": time.time()})
        return {"error": f"cannot read rows: {e}"}
    if gate_err:
        with _last_check_lock:
            LAST_CHECK.update({"fingerprint": None, "ok": False,
                               "bdf": target, "t": time.time()})
        return {"error": gate_err}
    bad = [r for r in rows if r["impossible"] or r["collision"]]
    # task-129 owner-scope rule (inventory 130 row 13): the VERDICT is
    # bound to the CHIP standing in the slot, read while the rows were
    # just read. No witness -> chip None -> the pre-129 bdf|queue binding
    # is kept honestly (and says so), never a silent chip claim.
    chk_chip, chk_chip_src = live_chip(target)
    fp = queue_fingerprint(target, norm, chk_chip)
    if bad:
        with _last_check_lock:
            LAST_CHECK.update({"fingerprint": None, "ok": False,
                               "bdf": target, "t": time.time(),
                               "chip": chk_chip})
        return {"error": "row preview failed: " + "; ".join(
            f"row {r['row']} " + ("unburnable delta" if r["impossible"]
                                  else "last-wins collision") for r in bad)}
    with _last_check_lock:
        LAST_CHECK.update({"fingerprint": fp, "ok": True, "bdf": target,
                           "t": time.time(), "count": len(norm),
                           "chip": chk_chip, "chip_source": chk_chip_src})
    try:
        _save_state("last-check.json", {"target": target, "fp": fp,
                                        "records": norm, "rows": rows})
    except Exception:
        pass
    return {"ok": True, "fingerprint": fp, "count": len(norm), "rows": rows,
            "chip": chk_chip, "chip_source": chk_chip_src,
            "fresh_s": CHECK_FRESH_S}


def queue_start_api(body):
    """POST /api/burn/queue_start — atomic arm + burn-campaign start.

    The reliable burn path was a 4-click choreography across three panels
    inside the 120 s token TTL (rev-66-ux-review.md F1); every scroll
    lost window. This composes the SAME gates in one request: arm_api owns
    the Goldilocks 4-check + identity gate and mints the token; glitch_start
    owns the record validation, placement policy and the campaign launch
    (its burn branch re-checks the identity gate and token — unchanged).
    Nothing is duplicated or weakened here; the TTL race simply cannot
    happen because arm and start are the same request."""
    recs = body.get("records") or []
    if not recs:
        return {"error": "queue is empty — queue records first (suggested "
                         "burns or custom rows) before arming"}
    # PREVIEW GATE (proven-tool discipline): a passing Check queue for THIS
    # exact queue must exist before the campaign may start.
    target0, err0 = resolve_target(body.get("bdf"))
    if target0 is None:
        return {"error": err0}
    try:
        recs = _norm_records(recs)
    except (KeyError, TypeError, ValueError, AttributeError) as e:
        return {"error": f"bad record in the queue: {e}"}
    fp = queue_fingerprint(target0, recs,
        # task-129 owner-scope rule (inventory 130 row 13, candidate
        # item 4): the START gate recomputes the fingerprint against the
        # chip witness read NOW — a check made for one card can never
        # vouch for a burn started after a swap into the same slot. A
        # check stored before chip binding (no 'chip' in LAST_CHECK) or
        # made with no readable witness (chip None) keeps the pre-129
        # bdf|queue binding, never a silent chip claim.
        # task-129c SAFETY FIX: force=True — 'read NOW' must bypass the
        # LIVE_CHIP TTL cache (10 s), or a card swapped INSIDE that
        # window answers the start gate with the PREVIOUS occupant's
        # cached key and the chip-scoped binding silently passes for a
        # chip that is no longer in the slot.
        live_chip(target0, force=True)[0])
    with _last_check_lock:
        lc = dict(LAST_CHECK)
    # forced fresh again: catches a swap landing BETWEEN the two reads
    now_chip = live_chip(target0, force=True)[0]
    if not (lc.get("ok") and lc.get("fingerprint") == fp
            and lc.get("bdf") == target0
            and time.time() - lc.get("t", 0) < CHECK_FRESH_S):
        if lc.get("ok") and lc.get("bdf") == target0 and "chip" in lc \
                and lc.get("chip") != now_chip:
            return {"error": "guard: the CHIP in this slot changed since "
                    "the last queue check — the check was made for the "
                    "previous occupant. Run Check queue again for the "
                    "card present now."}
        return {"error": "guard: run Check queue first — the burn queue must "
                "pass a full read-only check of THIS exact queue within "
                f"{CHECK_FRESH_S // 60} min before burning. If the queue "
                "changed since the last check, check again."}
    doubt = journal_doubt(_journal_path(), chip=now_chip)
    if doubt and body.get("ack_uncertain") is not True:
        if doubt["reason"] == "unverified":
            error = (f"an earlier burn of row {doubt['row']} was never "
                     "confirmed — nothing was burned now")
        elif doubt["reason"] == "damaged":
            error = ("the burn log has a damaged entry — nothing was "
                     "burned now")
        else:
            error = "the burn log cannot be read — nothing was burned now"
        return {"error": error, "journal_uncertain": True, "doubt": doubt}
    arm = arm_api({"phrase": "BURN", "bdf": body.get("bdf"),
                   "dump": body.get("dump")})
    if "error" in arm:
        return arm                       # precise arm-gate error, no token
    start_body = dict(body)
    start_body.update({"mode": "burn", "records": recs,
                       "token": arm["token"]})
    out = glitch_start(start_body)
    if "error" in out:
        return out                       # precise start error (running,
                                         # params, policy, identity re-check)
    return {"started": True, "records": out["records"],
            "token_ttl": arm["expires_in"], "token": arm["token"]}


# ---------------------------------------------------------------- glitch campaign
GLITCH: dict = {"running": False, "log": [], "stats": {}, "params": None,
                "error": None, "finished": None, "result": None,
                "window_held": False, "started": None}
glitch_lock = threading.Lock()
glitch_stop = threading.Event()
# Rail-scope state: ADC capability of the flashed pico firmware + the most
# recent per-shot NVVDD trace (populated only when the firmware reports an
# ADC and the campaign starts with trace=true).
ADC: dict = {"present": False, "sample_ns": None, "nvvdd": None}
TRACE: dict = {"seq": 0, "meta": None, "data": None}
trace_lock = threading.Lock()
# Live oscilloscope streaming ('S <hz>' firmware command — HP-local firmware
# extension of the dalzy DEBUG build). The streamer owns the pico serial
# while active; campaigns stop it first (shared port).
STREAM: dict = {"on": False, "hz": None, "card": None, "thread": None}
stream_lock = threading.Lock()
RING: list = []          # [(time.time(), mV)] trimmed to RING_MAX_S
RING_MAX_S = 130.0
ring_lock = threading.Lock()
RING_SEQ = [0]           # monotone sample counter (client cursor)


CONSOLE_LOG_ROTATE_BYTES = 8 << 20       # rotate console.log at 8 MiB
CONSOLE_LOG_TAIL_BYTES = 4 << 20         # keep the newest 4 MiB


def log_console_line(line):
    """console.log for the support bundle (evidence 122 A3(d)): the
    support bundle (support_bundle) and the full report (fr_components /
    report_facts) have ALWAYS read state_dir/console.log — now something
    finally writes it. Same append discipline as journal_append (no
    fsync needed per line); rotates at 8 MiB keeping the tail; a failed
    console log never breaks the caller."""
    try:
        p = _state_file("console.log")
        ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        with open(p, "a") as f:
            f.write(f"{ts}  {line}\n")
        if os.path.getsize(p) > CONSOLE_LOG_ROTATE_BYTES:
            with open(p, "rb") as f:
                f.seek(-CONSOLE_LOG_TAIL_BYTES, os.SEEK_END)
                tail = f.read()
            with open(p, "wb") as f:
                f.write(b"[console.log rotated - older tail trimmed]\n"
                        + tail)
    except OSError:
        pass


def glog(line):
    ts = datetime.now().strftime("%H:%M:%S")
    with glitch_lock:
        GLITCH["log"].append(f"{ts}  {line}")
        del GLITCH["log"][:-400]
    # persist across restarts: the log is campaign HISTORY, and console
    # restarts (deploys!) must not erase it (owner: "a campaign log
    # should already exist"). Dated in the file; today's lines render
    # bare-time again on reload.
    try:
        with open(os.path.join(CFG["state_dir"], "campaign.log"), "a") as f:
            f.write(f"{datetime.now().strftime('%Y-%m-%d')} {ts}  {line}\n")
    except OSError:
        pass
    # second durable copy for the support bundle (122 A3(d))
    log_console_line(line)
    # journald holds a second copy (the old log was memory-only and was
    # lost with the process; never again)
    print(f"{ts}  {line}", flush=True)


def ulog(action):
    """User-action audit trail: every POST is a deliberate human action —
    persist it with its outcome (state dir + journald). The owner asked
    for a per-session history of everything done in the console."""
    line = f"{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}  {action}"
    try:
        with open(os.path.join(CFG["state_dir"], "user_actions.log"),
                  "a") as f:
            f.write(line + "\n")
    except OSError:
        pass
    print("USER-ACTION  " + line, flush=True)


def ulog_campaign_end(params):
    """How a hunt or burn ended, for the session history. The request line
    only says that it started. Runs at the end of a burn, so it must never
    raise: a history line is not worth disturbing the campaign's state."""
    try:
        with glitch_lock:
            st = dict(GLITCH.get("stats") or {})
            result, err = GLITCH.get("result"), GLITCH.get("error")
        shots = st.get("shots") or []
        burned = st.get("burned") or []
        end = {"shots": st.get("attempts", 0), "result": result}
        if shots and shots[-1].get("outcome") == "goldilocks":
            end["opened_mv"] = shots[-1].get("v")
        if burned:
            end["rows_ok"] = sum(
                1 for b in burned
                if b.get("result") in ("VERIFY OK", "ALREADY BURNED"))
            end["rows_reported"] = len(burned)
        mode = "burn" if params.get("mode") == "burn" else "hunt"
        ulog(f"END {mode} -> " + json.dumps(end, default=str)
             + (f" ERROR {' '.join(str(err).split())[:300]}" if err else ""))
    except Exception as e:
        print(f"session history: end not recorded: {e}", flush=True)


def user_actions_api():
    p = os.path.join(CFG["state_dir"], "user_actions.log")
    try:
        with open(p) as f:
            lines = f.read().splitlines()
    except OSError:
        lines = []
    return {"actions": lines[-400:]}


def _compact(obj, n):
    try:
        s = json.dumps(obj, default=str, sort_keys=True)
    except Exception:
        s = str(obj)
    return s[:n]


def load_campaign_log():
    """Seed GLITCH['log'] from the persisted campaign log (called once at
    startup, before any worker thread runs)."""
    p = os.path.join(CFG["state_dir"], "campaign.log")
    try:
        with open(p) as f:
            lines = f.read().splitlines()
    except OSError:
        return
    today = datetime.now().strftime("%Y-%m-%d")

    def _disp(ln):
        parts = ln.split("  ", 1)
        if len(parts) == 2 and parts[0].startswith(today):
            return parts[0][11:] + "  " + parts[1]
        return ln
    GLITCH["log"] = [_disp(l) for l in lines[-400:]]
    if len(lines) > 2000:                 # keep the file bounded
        try:
            with open(p, "w") as f:
                f.write("\n".join(lines[-2000:]) + "\n")
        except OSError:
            pass


def vrm_unlock(card, retries=15):
    """VRM unlock via single-transaction PMBus commands (same as cli.py's
    _ensure_unlocked: bypasses the multi-transaction u/z firmware commands
    which fail when any single I2C read NACKs)."""
    for _ in range(retries):
        try:
            cml = card.read(0x25, 0x7E, 1)
            if cml[0] & 0x08:
                return True
            break
        except IOError:
            time.sleep(0.05)
    for reg, val in ((0xF2, b"\x25\x7c"), (0x13, b"\x00"), (0x46, b"\x29\x12")):
        for _ in range(retries):
            try:
                card.write(0x25, reg, val)
                break
            except IOError:
                time.sleep(0.05)
        else:
            return False
    return True


def vrm_temp_raw(card):
    """READ_TEMPERATURE_1 of the voltage controller, or None. A read only,
    tried once: telemetry must never delay or stop a hunt. The scale is
    taken as 0.1 C per bit, which the vendor has not confirmed."""
    try:
        r = str(card.cmd("@r 25 8d 02", until="I2C")).split()
        if r[:2] != ["I2C", "OK"] or len(r) != 4:
            return None
        raw = int(r[2], 16) | int(r[3], 16) << 8
        return raw if 0 < raw < 1500 else None
    except Exception:
        return None


def _log_goldilocks(bdf, bar, att, attempts, v_dip, params):
    """Append to goldilocks.jsonl in the state dir (same log format as the CLI:
    the profile is the full Attempt dataclass, all g parameters)."""
    try:
        serial = SERIAL_CACHE.get(bdf)
        if serial is None:
            serial = brd_serial(bar)
            SERIAL_CACHE[bdf] = serial
        entry = {"time": datetime.now().astimezone().isoformat(timespec="seconds"),
                 "serial": serial, "bdf": bdf, "adaptive": bool(params.get("adaptive")),
                 "attempts": attempts,
                 "profile": asdict(att)}
        with open(os.path.join(CFG["state_dir"], "goldilocks.jsonl"), "a") as f:
            f.write(json.dumps(entry) + "\n")
        glog(f"goldilocks logged (serial={serial})")
    except Exception as e:
        glog(f"warn: goldilocks.jsonl append failed: {e}")


def _known_settings(bdf, bar0_cls, pick):
    """Settings that opened this exact card before, from goldilocks.jsonl.
    Any doubt (no serial, no file) means None: the normal search runs."""
    try:
        serial = SERIAL_CACHE.get(bdf)
        if serial is None:
            with card_lock:
                with bar0_cls(bdf) as bar:
                    serial = brd_serial(bar)
        if not serial:
            return None
        with open(os.path.join(CFG["state_dir"], "goldilocks.jsonl")) as f:
            return pick(f, serial)
    except Exception:
        return None


def burn_campaign_final(records, results):
    """Pure decision for burn-on-goldilocks campaigns: does this Goldilocks
    hit END the campaign? Classify mode (no records): always yes. Burn mode:
    only when EVERY record reached success (VERIFY OK, or ALREADY BURNED by
    an earlier partial run) — an ABORT (e.g. window closed mid-arm) or
    VERIFY FAIL is NOT final; the campaign keeps firing attempts (no-retry:
    each attempt is a fresh glitch, not a re-burn)."""
    if not records:
        return True
    return len(results) == len(records) and all(
        r in ("VERIFY OK", "ALREADY BURNED") for r in results)


def _retarget_pair_gate(rd, wr, records):
    """The P2P retarget is two rows that only make sense together, and the
    planner refuses a half-burned pair forever. So both rows must read
    exactly the factory words, twice, before either is written. Also fills
    in `old`: the page sends 0 for rows it could not read, which would let
    the header burn and then abort the data row. Read-only."""
    try:
        pair = [rec for rec in records
                if rec.get("kind") == "iff"
                and rec["row"] not in IFF_MACRO_ROWS]
        if not pair:
            return None
        try:
            from . import ga100_ff as ff
        except ImportError:
            import ga100_ff as ff
        if len(pair) != 2:
            return (f"retarget pair: expected exactly two records, got "
                    f"{len(pair)}")
        row = pair[0]["row"]
        rows = (row, row + 1)
        if (row < 488 or pair[1]["row"] != row + 1
                or pair[0]["value"] != ff.P2P_HEADER
                or pair[1]["value"] != 0xFFFFFFFF):
            return (f"retarget pair: expected rows {rows[0]} and {rows[1]} "
                    f"with values 0x{ff.P2P_HEADER:08X} and 0xFFFFFFFF; "
                    f"got rows {[r['row'] for r in pair]} and values "
                    f"{[r['value'] for r in pair]}")
        en_sw = rd(EN_SW_OVERRIDE)
        if en_sw != 0:
            wr(EN_SW_OVERRIDE, 0)
            time.sleep(0.05)
        try:
            first = [read_row_via(rd, wr, rec["row"]) for rec in pair]
            second = [read_row_via(rd, wr, rec["row"]) for rec in pair]
        finally:
            if en_sw != 0:
                wr(EN_SW_OVERRIDE, en_sw)
                time.sleep(0.05)
        expected = [ff.TRAP13_HEADER, ff.TRAP13_DATA]
        if first != second or first != expected:
            return (f"retarget pair: rows {rows[0]} and {rows[1]} read "
                    f"{first} then {second}; expected {expected}")
        for rec, value in zip(pair, first):
            rec["old"] = value
        return None
    except Exception as e:
        return f"retarget pair: cannot verify the queue — {e}"


def _burn_records_in_window(bar, records, bdf, params, stats):
    """Run the burn; whatever goes wrong, the campaign must END here. An
    error that escaped used to reach the shot loop, which reset the card and
    glitched it again with an unfinished plan in its fuses."""
    try:
        _burn_records(bar, records, bdf, params, stats)
    except Exception as e:
        stats["burn_stop"] = True
        stats["burn_aborts"] += 1
        # every record issued so far was read back inside burn_execute, so
        # no row is half-written: the plan is only unfinished
        glog(f">>> BURN STOPPED between records: {e} — "
             f"{len(stats['burned'])} of {len(records)} record(s) done, "
             "no more shots will be fired")


def _burn_records(bar, records, bdf, params, stats):
    """Burn queued records on an OPEN window (bar must be an open Bar0).
    Shared by the in-loop goldilocks path AND the pre-shot path (window
    already held from a previous campaign — no needless glitch shot).
    Sets stats['burned'], stats['burn_aborts'], and stats['goldilocks']
    only when the whole campaign verifies final."""
    glog(">>> burning records now (same process, no further restore)")
    results = []
    burned_ok = []
    journal = _journal_path()
    open_fusectrl(bar.rd32, bar.wr32)
    ro = ReadOnlyFuse(bar.rd32, bar.wr32)
    pair_err = _retarget_pair_gate(ro, ro.wr, records)
    for i, rec in enumerate(records):
        if (rec.get("kind") == "iff"
                and rec["row"] not in IFF_MACRO_ROWS
                and not any(r.get("kind") == "iff"
                            and r["row"] not in IFF_MACRO_ROWS
                            for r in records[:i])):
            pair_err = _retarget_pair_gate(ro, ro.wr, records)
        # Fresh read of the card before EVERY record, over everything still
        # to burn: a bad last record stops the queue before the first write.
        gate_err = pair_err or _queue_plane_gate(ro, ro.wr, records[i:])
        if gate_err:
            rrep = {"result": f"ABORT — {gate_err} (no writes issued "
                              "for this record)"}
        else:
            try:
                rrep = burn_execute(
                    bar.rd32, bar.wr32,
                    rec["row"], rec["value"],
                    rec.get("old", 0), bdf=bdf,
                    journal=journal,
                    ack_uncertain=bool(params.get("ack_uncertain")),
                    kind=rec.get("kind", "ff"),
                    pass_no=rec.get("pass"),
                    boot_id=rec.get("boot_id") or params.get("boot_id"))
            except Exception as e:
                rrep = {"result": f"ABORT — burn interrupted: {e}",
                        "command_issued": True}
        res = rrep.get("result")
        glog(f"    row {rec['row']}: {res}")
        # value rides along so the UI can bind a result to the EXACT
        # queued word — a re-allocated row must never prune another
        # record on a stale result (owner rule 2026-12-01: records leave
        # the queue live, on VERIFY OK, not only after the campaign).
        stats["burned"].append({"row": rec["row"], "result": res,
                                "value": rec["value"],
                                # 184 item 4: the actual readback + post-burn
                                # last-wins scan rides to the client so the
                                # GUI renders Predicted vs Actual per record
                                # (178 item 10; deleted-code restore).
                                "after_state": rrep.get("after_state")})
        results.append(res)
        if res in ("VERIFY OK", "ALREADY BURNED"):
            burned_ok.append((rec["row"], rec["value"]))
        else:
            stats["burn_aborts"] += 1
            # FAIL-FAST: any non-success (abort, failed read-back, or an
            # interrupted burn) invalidates the whole queue for this window;
            # stop the campaign — the operator fixes the named check and
            # re-arms. Never reset the card and shoot again after a failure.
            stats["burn_stop"] = True
            if rrep.get("command_issued"):
                stats["keep_power_on"] = True
                glog(f">>> KEEP THE POWER ON: row {rec['row']} may be "
                     "half-written. Do not restart or unplug this computer yet.")
            _skipped = len(records) - len(results)
            glog(f">>> FAIL-STOP at row {rec['row']} — campaign stopped"
                 + (f", {_skipped} record(s) not attempted" if _skipped else ""))
            break
    # Only an all-success burn is final; an ABORT is logged, not counted,
    # and the caller's loop keeps firing attempts (re-glitch).
    if burn_campaign_final(records, results):
        # M4: multi-record burn — re-read the whole burned image twice
        # (ref read_rows(passes=2) == final_rows) before claiming/holding.
        if len(burned_ok) >= 2 and not burn_image_verify(
                bar.rd32, bar.wr32, burned_ok):
            stats["image_verify"] = "IMAGE VERIFY FAILED"
            stats["burn_stop"] = True
            stats["keep_power_on"] = True
            stats["keep_power_row"] = None      # which row is not known
            glog(">>> IMAGE VERIFY FAILED — burned rows do not match "
                 "the intended image. KEEP THE POWER ON: do not restart or "
                 "unplug this computer yet.")
        else:
            stats["goldilocks"] = True
    else:
        if stats.get("burn_stop"):
            glog(">>> burn FULL STOP — queue not burned; the abort line "
                 "names the failing check — fix it, re-arm, re-start")
        else:
            glog(">>> burn not final — not holding the window; "
                 "continuing attempts")


# ---------------------------------------------------------------- shot rules
# CiMP (darkmaniac7/cmp170hx-8gb-vfi-tools) lab rules, adopted 2026-12-06.
# A write-locked MP2888B ACKS the dip writes and DISCARDS them: the reply
# must show pwd=1 and e1=0xc2fa or the shot never ran and reading it as
# "under" poisons the whole timing map. The HP 4100-attempt zero-hit night
# (2026-11-26) is the incumbent candidate for this failure.
SHOT_RECEIPT_PWD = 1
SHOT_RECEIPT_E1 = 0xC2FA
# The classic near-miss privilege mask: DSOV flipped, one bit shut. Their
# lab: one card gave ~600 "hits" stuck at this mask — real hits often came
# one or two steps AFTER such a frame, so keep shooting, never sense it.
SENTINEL_MASK = 0xFFFFFEFE
# Community cap: nothing hits after ~500 shots on one host boot.
BOOT_MAX_SHOTS = 450
BOOT_MAX_LOST = 150


def shot_receipt_ok(rep) -> bool:
    """True when the firmware reply proves the dip writes landed."""
    return bool(getattr(rep, "pwd", False)) and \
        getattr(rep, "e1", 0) == SHOT_RECEIPT_E1


def is_sentinel(v) -> bool:
    """DSOV 0 + CRC 0x55 but the privilege mask is the one-bit-shut
    near-miss: close, NOT burnable, and a useful compass sign."""
    return (v.dsov == 0 and v.crc_status == 0x55
            and v.priv_mask == SENTINEL_MASK and not v.passed)


def _boot_id():
    try:
        with open("/proc/sys/kernel/random/boot_id") as f:
            return f.read().strip()
    except OSError:
        return ""


def _ledger_path(state_dir=None):
    return os.path.join(state_dir or CFG["state_dir"], "shot-ledger.json")


def ledger_load(boot_id, path=None):
    """This boot's shot counters; reset the moment boot_id changes (a real
    boot is exactly what resets the community ~500-shot ceiling)."""
    try:
        with open(path or _ledger_path()) as f:
            d = json.load(f)
    except (OSError, ValueError):
        d = {}
    if d.get("boot_id") != boot_id:
        d = {"boot_id": boot_id, "shots": 0, "lost": 0}
    return d


def ledger_save(d, path=None):
    p = path or _ledger_path()
    try:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        tmp = p + ".tmp"
        with open(tmp, "w") as f:
            json.dump(d, f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, p)
    except OSError:
        pass  # the ledger is campaign hygiene, never a reason to die


def ledger_exceeded(d, params):
    """(bool, why): per-boot shot/loss caps from params with CiMP defaults."""
    if d["shots"] >= int(params.get("max_shots_per_boot", BOOT_MAX_SHOTS)):
        return True, f"{d['shots']} shots this boot (cap " \
                     f"{params.get('max_shots_per_boot', BOOT_MAX_SHOTS)}: " \
                     "nothing hits past ~500 on one boot — cold-boot and resume)"
    if d["lost"] >= int(params.get("max_lost_per_boot", BOOT_MAX_LOST)):
        return True, f"{d['lost']} lost shots this boot (cap " \
                     f"{params.get('max_lost_per_boot', BOOT_MAX_LOST)})"
    return False, ""


def campaign_worker(params, records):
    stats = {"attempts": 0, "valid": 0, "lost": 0, "nack": 0,
             "no_dip": 0, "sentinel": 0, "controller_off": False,
             "poisoned": 0,
             "dsov_zero": 0, "goldilocks": False, "burned": [],
             "burn_aborts": 0, "burn_stop": False}
    with glitch_lock:
        GLITCH["stats"] = stats
    try:
        from ..glitch import Card, Attempt          # lazy: needs pyserial + pico
        from ..bar0 import Bar0, quiet_link_errors, restore
        from ..classify import classify
        from ..adaptive import (Hunt, Planner, classify_outcome,
                                known_settings)
    except Exception as e:
        glog(f"ABORT — ga100vfi import failed: {e}")
        with glitch_lock:
            GLITCH["running"] = False
            GLITCH["error"] = str(e)
        return
    try:
        with card_lock:      # never open while an idle ADC probe holds the port
            card = Card(params.get("port", "/dev/ttyACM0"))
    except Exception as e:
        # raw stays in the SERVER log; the on-screen campaign log (glog)
        # is a visible surface and must never carry a raw str(e)
        print(f"ABORT — cannot open pico serial (raw): {e}", file=sys.stderr)
        with glitch_lock:
            GLITCH["running"] = False
            GLITCH["error"] = humanize_pico_port_error(
                e, params.get("port", "/dev/ttyACM0"))
        return
    bdf = params.get("bdf", CFG["bdf"])
    try:
        card.cmd("@q", 0.3)
        card.cmd("@F 1000000", 0.3)
        banner = card.cmd("v", 0.5).strip()
        glog("pico firmware: " + banner)
        m_ns = re.search(r"sample_ns=([\d.]+)", banner)
        m_nv = re.search(r"nvvdd=(-?[\d.]+)", banner)
        ADC["present"] = bool(m_ns or m_nv)
        ADC["sample_ns"] = float(m_ns.group(1)) if m_ns else None
        ADC["nvvdd"] = float(m_nv.group(1)) if m_nv else None
        want_trace = bool(params.get("trace")) and ADC["present"]
        if params.get("trace") and not ADC["present"]:
            glog("rail trace requested but firmware reports no ADC — skipped")
        elif want_trace:
            glog(f"rail scope: ADC trace ON ({ADC['sample_ns']:g} ns/sample, "
                 "adds ~7 s/shot for the trace dump)")
        if records:
            glog(f"ARMED burn-on-goldilocks: {len(records)} record(s): " +
                 ", ".join(f"row {r['row']} <- 0x{r['value']:08X}" for r in records))
        planner = None
        v_dip = params.get("v_dip", 354)
        delay = params.get("delay", 117)
        pw = params.get("pw", 198)
        # t_dip was hardcoded -60; now a param with the same default so the
        # Lab in-window regime (+50 us after PEX_RST release) is expressible.
        t_dip = params.get("t_dip", -60)
        base = {"pulses": params.get("pulses", 3), "t_dip": t_dip,
                "v_restore": params.get("v_restore", 750),
                "gap": params.get("gap", 150)}
        fire = {**base, "v_dip": v_dip, "delay": delay, "pw": pw,
                "phase": "fixed"}
        hunt = None

        def add_shot(outcome, temp, trace, verdict=None):
            shot = {"n": n, "t": datetime.now().strftime("%H:%M:%S"),
                    "outcome": outcome, "v": v_dip, "delay": delay, "pw": pw,
                    "pulses": fire["pulses"], "phase": fire["phase"]}
            if temp is not None:
                shot["temp"] = temp
            if trace:       # measured by the Pico, never derived from v_dip
                shot["trough"] = round(min(trace) * 3300.0 / 4095.0)
            if verdict is not None:
                shot["dsov"], shot["crc"] = verdict.dsov, verdict.crc_status
            stats.setdefault("shots", []).append(shot)
        prechecked = False
        # ONE universal gate everywhere (owner verdict after 4 rounds):
        # the pre-shot decision uses the SAME burn_window the burn itself
        # executes — if it says open, the burn WILL run; if the burn
        # aborts anyway, the loop must not re-glitch a card the gate
        # says is ready (that loop was the bug).
        try:
            with card_lock:
                with Bar0(bdf) as bar:
                    open_fusectrl(bar.rd32, bar.wr32)
                    wok, wchecks = burn_window(bar.rd32)
                    if wok:
                        if records:
                            glog(">>> burn gate OPEN — burning "
                                 "now, no glitch shot fired")
                            _burn_records_in_window(bar, records, bdf,
                                                    params, stats)
                            prechecked = bool(stats["goldilocks"])
                            if not prechecked:
                                # gate said go, burn still aborted:
                                # retrying glitch shots cannot help —
                                # the abort line names the failing check
                                glog(">>> burn aborted under the same "
                                     "gate that opened it — NOT "
                                     "re-glitching; see abort lines "
                                     "above (failing check named)")
                                prechecked = True
                        else:
                            glog(">>> burn gate OPEN — no glitch "
                                 "shots needed; holding the window")
                            stats["goldilocks"] = True
                            prechecked = True
                    else:
                        bad = [c["name"] for c in wchecks if not c["ok"]]
                        glog("gate closed (" + ", ".join(bad) +
                             ") — starting glitch attempts")
        except Exception as e:
            glog(f"pre-shot gate check failed ({e}) — "
                 "starting glitch attempts")
        if not prechecked:
            ports = quiet_link_errors(bdf)
            bad = [f"{p} ({why})" for p, why in ports if why]
            if bad or not ports:
                glog("WARNING — PCIe error reports could not be turned off"
                     + (": " + "; ".join(bad) if bad else "")
                     + ". If the computer crashes during a shot, this is "
                     "the likely cause")
            else:
                glog("PCIe error reports are off until the next restart, so "
                     "that a shot does not crash the computer ("
                     + ", ".join(p for p, _ in ports) + ")")
        if params.get("adaptive") and not prechecked:
            known = _known_settings(bdf, Bar0, known_settings)
            # 3D CRC-guided planner searching (v_dip, delay, pw) together.
            # A card's own winning delay/pw beat the campaign's as seeds.
            seed = known if known and known["pulses"] == base["pulses"] \
                else fire
            planner = Planner(params.get("min_v", 300), params.get("max_v", 380),
                              seed_delay=seed["delay"], seed_pw=seed["pw"])
            hunt = Hunt(planner, base, known,
                        short_pulse=params.get("short_pulse", True))
            if known:
                glog("this card opened before with v_dip={v_dip} delay={delay} "
                     "pw={pw} pulses={pulses} — repeating that first"
                     .format(**known))
            glog(f"adaptive: 3D (v_dip, delay, pw) CRC-guided search over "
                 f"{params.get('min_v', 300)}-{params.get('max_v', 380)} mV "
                 f"(seed delay {seed['delay']} µs, pw {seed['pw']} µs; fixed "
                 "v_dip ignored)" +
                 (f"; short single pulses join after {Hunt.SEARCH_FIRST} shots"
                  if hunt.short_codes else ""))
        # 0xBADFxxxx fuse-controller reads are often TRANSIENT flaps, not a
        # dead card (bench HP, card sn-…(scrubbed), 2026-11-29: our worker stopped
        # on the FIRST flap ten times in a row; the poison-blind dalzy code
        # kept firing on the same card minutes later and hit Goldilocks at
        # attempt 45 — no power cycle in between). Keep shooting; stop only
        # on a streak of CONSECUTIVE poisons (a truly dead controller
        # poisons every read).
        poison_streak = 0
        poison_stop = int(params.get("poison_stop", 5))
        # CiMP per-boot hygiene: shot/loss caps reset only by a real boot;
        # the FIRST scored shot of a boot starts from the GPU's own PWM-VID
        # rail and lands 26-40 mV shallower — it is logged, never scored
        # into the planner (none of the CiMP lab's 12 goldilocks was one).
        ledger = ledger_load(_boot_id())
        budget_stop = False
        undone = False
        for n in range(1, (0 if prechecked
                           else params.get("max_attempts", 100)) + 1):
            if glitch_stop.is_set():
                glog("STOPPED by user")
                break
            over, why = ledger_exceeded(ledger, params)
            if over:
                stats["budget_stop"] = True
                budget_stop = True
                glog(f"BOOT BUDGET — {why}")
                break
            first_of_boot = ledger["shots"] == 0
            stats["attempts"] = n
            cooldown = float(params.get("cooldown_s", 1.0))
            if not vrm_unlock(card):
                glog("VRM unlock failed — stopping")
                break
            stats["boot"] = {
                "shots": ledger["shots"], "lost": ledger["lost"],
                "max_shots": int(params.get("max_shots_per_boot",
                                            BOOT_MAX_SHOTS)),
                "max_lost": int(params.get("max_lost_per_boot",
                                           BOOT_MAX_LOST))}
            if hunt:
                fire = hunt.next_shot()
                v_dip, delay, pw = fire["v_dip"], fire["delay"], fire["pw"]
                if fire["method"] != stats.get("method"):
                    glog(f"[{n}] now: " + {
                        "known": "settings that opened this card before",
                        "short": "short single pulses",
                        "search": "adaptive search"}[fire["method"]])
                stats["method"] = fire["method"]
                cooldown = max(cooldown, fire["rest_s"])
            att = Attempt(v_dip_mv=v_dip, t_dip_us=fire["t_dip"],
                          v_restore_mv=fire["v_restore"], t_restore_us=-20,
                          t_revert_us=0, fast=1, hold_ms=0,
                          pulses=fire["pulses"], pw=pw, gap=fire["gap"],
                          delay=delay, revert=0)
            temp = vrm_temp_raw(card)
            changed = []
            quiet_link_errors(bdf, changed=changed)
            if changed and not undone:
                undone = True
                glog(f"[{n}] the computer had turned PCIe error reports back "
                     f"on ({', '.join(sorted(set(changed)))}) — off again, "
                     "checked before every shot")
            try:
                with card_lock:      # no status read while the link drops
                    rep = card.attempt(att)
            except IOError as e:
                glog(f"[{n}] glitch err {e}")
                continue
            if rep.writes_failed > 0:
                stats["nack"] += 1
                glog(f"[{n}] nack wf={rep.writes_failed}")
                continue
            # The reply is the receipt: a write-locked controller ACKs the
            # dip writes and discards them, and the shot would be scored as
            # "under" forever. CiMP rule: require pwd=1, e1=0xc2fa.
            if params.get("require_shot_receipt", True) and \
                    not shot_receipt_ok(rep):
                stats["no_dip"] += 1
                glog(f"[{n}] NO-DIP — the controller DROPPED the dip writes "
                     f"(reply pwd={int(bool(rep.pwd))} e1=0x{rep.e1:04x}, "
                     "want pwd=1 e1=0xc2fa): the shot never ran and is NOT "
                     "scored. Re-unlock the VRM if this repeats.")
                continue
            # MP2888B output-off latch (CiMP "controller off"): the rail
            # reads ~41 mV, the card has no core power, nothing short of a
            # power cycle recovers it — stop instead of grinding attempts.
            nv = getattr(rep, "nvvdd", None)
            if nv is not None and nv < 0.10:
                stats["controller_off"] = True
                glog(f"[{n}] CONTROLLER OFF — reply rail {nv * 1000:.0f} mV: "
                     "the VRM switched its output off; the card has no core "
                     "power until a full power cycle. Campaign stopped.")
                break
            tr_data = None
            if want_trace:
                try:
                    tr_data = card.trace()
                except Exception:
                    tr_data = None
            if not restore(bdf, wait_s=2.0):
                stats["lost"] += 1
                ledger["lost"] += 1
                ledger_save(ledger)
                if planner:      # a lost link reads as a too-deep shot
                    hunt.record("lost")
                    stats["planner"] = _planner_snapshot(planner)
                add_shot("lost", temp, tr_data)
                if tr_data is not None:
                    _store_trace(tr_data, n, v_dip, "lost")
                # a lost shot still fired its pulses — rest the VRM before
                # the next one (back-to-back lost shots hammered the card)
                if cooldown > 0 and n < params.get("max_attempts", 100):
                    glog(f"[{n}] cooldown {cooldown:g}s (after link loss)")
                    if glitch_stop.wait(cooldown):
                        glog("STOPPED by user (during cooldown)")
                        break
                continue
            verdict = None
            with card_lock:
                outcome = "lost"
                try:
                    with Bar0(bdf) as bar:
                        # FUSECTRL, not PMC_BOOT_0: poison-safe liveness —
                        # a 0xBADFxxxx controller must not be read further
                        if bar.rd32(0x00820000) == 0xFFFFFFFF:
                            glog(f"[{n}] ffff")
                        else:
                            v = classify(bar)
                            outcome = classify_outcome(v) if planner else (
                                "poisoned" if v.poisoned else
                                "goldilocks" if v.passed else
                                "hit" if v.dsov == 0 and v.crc_status == 0x55
                                else "over" if v.dsov == 0 else "under")
                            if outcome == "poisoned":
                                # 0xBADF____ read: not a voltage data point
                                # (never reaches the planner). Usually a
                                # TRANSIENT flap that clears within seconds
                                # — keep shooting; stop only on a streak of
                                # consecutive poisons (poison_stop, 0=never).
                                stats["poisoned"] += 1
                                add_shot("poisoned", temp, tr_data)
                                if hunt:
                                    hunt.record("poisoned")
                                poison_streak += 1
                                if poison_stop and poison_streak >= poison_stop:
                                    glog(f"[{n}] FUSE CONTROLLER POISONED "
                                         f"(0xBADF____) {poison_streak}x in a "
                                         "row — controller looks truly dead; "
                                         "stopping this boot")
                                    break
                                glog(f"[{n}] fuse controller poisoned "
                                     f"(0xBADF____) — transient flap "
                                     f"({poison_streak}/{poison_stop or 'inf'}), "
                                     "continuing")
                                continue
                            poison_streak = 0
                            verdict = v
                            stats["valid"] += 1
                            ledger["shots"] += 1
                            ledger_save(ledger)
                            if v.dsov == 0:
                                stats["dsov_zero"] += 1
                            if outcome != "goldilocks" and is_sentinel(v):
                                stats["sentinel"] += 1
                                glog(f"[{n}] SENTINEL frame (mask "
                                     "0xfffffefe): DSOV flipped, one bit "
                                     "shut — NOT burnable, but a real hit "
                                     "often lands one or two steps later: "
                                     "keep shooting, never sense this")
                            glog(f"[{n}] v_dip={v_dip} {outcome} dsov={v.dsov} "
                                 f"crc=0x{v.crc_status:x} "
                                 f"priv=0x{v.priv_mask:08x}" +
                                 ("  << GOLDILOCKS" if v.passed else ""))
                            if v.passed:
                                _log_goldilocks(bdf, bar, att, n, v_dip, params)
                                if records:
                                    glog(">>> GOLDILOCKS")
                                    _burn_records_in_window(bar, records,
                                                            bdf, params, stats)
                                else:
                                    stats["goldilocks"] = True
                except Exception as e:
                    glog(f"[{n}] classify err {e}")
                if planner and outcome != "goldilocks":
                    if first_of_boot and params.get("skip_first_shot", True):
                        glog(f"[{n}] first scored shot of this boot — "
                             "logged, NOT fed to the planner (it starts "
                             "from the PWM-VID rail and reads 26-40 mV "
                             "shallower; CiMP rule)")
                        hunt.record(outcome, learn=False)
                    else:
                        hunt.record(outcome)
                    stats["planner"] = _planner_snapshot(planner)
                if outcome == "lost":
                    stats["lost"] += 1
                    ledger["lost"] += 1
                    ledger_save(ledger)
                add_shot(outcome, temp, tr_data, verdict)
                if tr_data is not None:
                    _store_trace(tr_data, n, v_dip, outcome)
                if outcome == "goldilocks" and (not records
                                                or stats["goldilocks"]
                                                or stats.get("burn_stop")):
                    break   # burn mode: all-VERIFY-OK burn OR fail-stop ends it
            # Mandatory inter-shot VRM rest: a campaign that fired 100 shots
            # back-to-back in ~2 min fatigued the VRM and turned the results
            # into noise (306 mV read "over", 356 "under"). Reached on the
            # normal classify path; the link-lost path has its own wait above
            # (it fired real pulses). The nack/IOError `continue`s (un-fired
            # shots), the goldilocks `break` and the poisoned-flap `continue`
            # skip it by design, as does the last attempt.
            # Stop-aware wait so POST /api/glitch/stop stays responsive.
            if (cooldown > 0 and n < params.get("max_attempts", 100)
                    and not glitch_stop.is_set()):
                glog(f"[{n}] cooldown {cooldown:g}s (VRM rest)")
                if glitch_stop.wait(cooldown):
                    glog("STOPPED by user (during cooldown)")
                    break
    except Exception as e:
        glog(f"ABORT — {e}")
        with glitch_lock:
            GLITCH["error"] = str(e)
    finally:
        # A Goldilocks window is the entire point of the campaign: closing it
        # with an automatic revert made the console useless for anything that
        # must happen IN the window (verify, explore, standalone burn). With
        # no_revert (default ON for console campaigns) a Goldilocks result now
        # KEEPS the window open; every other ending (exhausted / stopped /
        # error / no-goldilocks) still reverts so an interrupted run can never
        # leave NVVDD low. Serial is always released so /api/revert can open
        # the pico afterwards.
        # A failed row is repaired INSIDE the window: closing it means a card
        # reset, and the reset makes the card start with that row.
        failed = bool(stats.get("keep_power_on"))
        held = (bool(stats["goldilocks"]) or failed) and \
            params.get("no_revert", True)
        with glitch_lock:
            GLITCH["window_held"] = held
        if held and failed:
            glog("BURN FAILED — window HELD OPEN so the row can be repaired "
                 "without resetting the card. Scan the card and run Check.")
        elif held:
            glog("GOLDILOCKS — window HELD OPEN (no VRM revert). PMBus stays "
                 "handed-off: press Revert VRM when done or cold-boot. "
                 "CAUTION: the window can close without warning; check the "
                 "live window status before you burn.")
        else:
            try:
                card.revert()      # AGENTS.md rule 5: hand PMBus control back
            except Exception as e:
                glog(f"warn: VRM revert failed: {e}")
        try:
            card.close()
        except Exception:
            pass
        with glitch_lock:
            GLITCH["running"] = False
            GLITCH["finished"] = datetime.now().isoformat(timespec="seconds")
            GLITCH["result"] = ("goldilocks" if stats["goldilocks"] else
                                "burn stopped" if stats.get("burn_stop") else
                                "stopped" if glitch_stop.is_set() else
                                "boot-budget" if stats.get("budget_stop")
                                else "exhausted")
        ulog_campaign_end(params)


def _planner_snapshot(planner):
    """task 231: planner introspection for the observer — planner.stats()
    extended with the FIRED arm's bracket bounds (lo/hi mV of the deepest
    under / shallowest deep pair the arm has actually observed) and the
    last_decision phase. Honest by construction: bracket is None until a
    real bracket exists — the UI then shows the best POINT, never bounds
    it does not have."""
    if planner is None:
        return None
    try:
        st = dict(planner.stats())          # shots/arms/clusters/decision
        ld = st.get("decision") or {}
        st["phase"] = ld.get("phase")
        bracket = None
        arm_xy = ld.get("arm")
        if arm_xy:
            arm = planner.arms.get((arm_xy[0], arm_xy[1]))
            vm = getattr(arm, "vmodel", None) if arm else None
            if vm is not None and vm.min_under_mv is not None \
                    and vm.max_deep_mv is not None:
                bracket = [round(vm.max_deep_mv), round(vm.min_under_mv)]
        st["bracket"] = bracket
        return st
    except Exception:
        return None


def mock_campaign_worker(params):
    """task 231: scripted campaign for --mock benches — NO serial, NO card.
    Fills GLITCH exactly like the real worker (started/params/stats/
    window_held/finished/result + a planner snapshot) on a fixed shot
    schedule that exercises every outcome marker: two no-effect unders,
    one poisoned, one lost, one over, then GOLDILOCKS. While it runs,
    master_plan's mock branch answers the verbatim live busy 409 — the
    busy-wait UX is testable deterministically and nothing touches
    hardware."""
    stats = {"attempts": 0, "valid": 0, "lost": 0, "nack": 0,
             "no_dip": 0, "sentinel": 0, "controller_off": False,
             "poisoned": 0,
             "dsov_zero": 0, "goldilocks": False, "burned": [],
             "burn_aborts": 0, "burn_stop": False, "shots": []}
    with glitch_lock:
        GLITCH["stats"] = stats
    sched = [(354, "under"), (340, "under"), (330, "poisoned"),
             (336, "lost"), (338, "over"), (334, "goldilocks")]
    stopped = False
    try:
        for n, (v, outcome) in enumerate(sched, 1):
            if glitch_stop.wait(1.0):
                stopped = True
                glog("STOPPED by user (mock campaign)")
                break
            with glitch_lock:
                stats["attempts"] = n
                if outcome == "poisoned":
                    stats["poisoned"] += 1
                elif outcome == "lost":
                    stats["lost"] += 1
                else:
                    stats["valid"] += 1
                if outcome == "goldilocks":
                    stats["goldilocks"] = True
                stats["shots"].append({"n": n, "outcome": outcome, "v": v,
                                       "t": datetime.now().strftime("%H:%M:%S"),
                                       "phase": "coarse" if n < 3 else "bracketing",
                                       "delay": params["delay"],
                                       "pw": params["pw"]})
                stats["planner"] = {
                    "shots": n, "arms": 1, "clusters": 1,
                    "decision": {"n": n, "phase": "coarse" if n < 3 else "bracketing",
                                 "arm": [params["delay"], params["pw"]],
                                 "v_hint": v},
                    "phase": "coarse" if n < 3 else "bracketing",
                    "bracket": [332, 340] if n >= 3 else None}
            glog(f"[{n}] v_dip={v} {outcome} dsov=0 crc=0x55 "
                 "priv=0x00000000 mock-schedule" +
                 ("  << GOLDILOCKS" if outcome == "goldilocks" else ""))
    finally:
        held = bool(stats["goldilocks"]) and params.get("no_revert", True)
        with glitch_lock:
            GLITCH["window_held"] = held
            GLITCH["running"] = False
            GLITCH["finished"] = datetime.now().isoformat(timespec="seconds")
            GLITCH["result"] = ("goldilocks" if stats["goldilocks"]
                                else "stopped" if stopped else "exhausted")


def glitch_start(body):
    if barwindow.PAUSED.is_set():
        return {"error": "the cards are being detected again — try again in "
                         "a minute"}
    if STREAM["on"]:
        adc_stream_stop_api()   # campaign needs the shared pico serial
    with glitch_lock:
        if GLITCH["running"]:
            return {"error": "campaign already running"}
    target, err = resolve_target(body.get("bdf"))
    if target is None:
        return {"error": err}
    if CFG["mock"]:
        # task 231B: the scripted mock campaign is OPT-IN (body flag
        # mock_campaign) — every pre-231 mock caller (unit suites, die-gate,
        # verify11) keeps the historic instant refusal; only the bench
        # observer flow asks for the scripted worker. Without this gate a
        # background campaign thread leaks into suites that never asked for
        # one and contends glitch_lock (231B full-pytest flake root cause).
        if not body.get("mock_campaign"):
            return {"error": "glitch not available in mock mode — run the console "
                    "without --mock"}
        # task 231: mock campaign hook — a scripted, hardware-free campaign
        # that HOLDS the card lock exactly like a real hunt (master_plan
        # answers the verbatim live busy 409 while it runs; /api/glitch/stop
        # releases). No serial is opened; the shot schedule is fixed and
        # exercises every outcome marker the observer renders (one
        # goldilocks, one poisoned, one lost among the no-effect shots).
        glitch_stop.clear()
        params = {
            "bdf": target,
            "mode": str(body.get("mode") or "classify"),
            "adaptive": False,
            "v_dip": int(body.get("v_dip", 354)),
            "delay": int(body.get("delay", 117)),
            "pw": int(body.get("pw", 198)),
            "pulses": int(body.get("pulses", 3)),
            "max_attempts": 6,
            "cooldown_s": 1.0,
            "port": str(body.get("port") or "mock"),
            "no_revert": bool(body.get("no_revert", True)),
            "mock_campaign": True,
        }
        with glitch_lock:
            if GLITCH["running"]:
                return {"error": "campaign already running"}
            GLITCH.update({"running": True, "started": datetime.now().isoformat(
                               timespec="seconds"),
                           "log": [], "stats": {}, "params": params,
                           "error": None, "finished": None, "result": None,
                           "window_held": False})
        t = threading.Thread(target=mock_campaign_worker, args=(params,),
                             daemon=True)
        with glitch_lock:
            GLITCH["thread"] = t
        t.start()
        glog(f"mock campaign started — scripted schedule, no serial "
             f"(mode {params['mode']})")
        return {"started": True, "mock": True, "params": params, "records": 0}
    bound = driver_of(target)
    if bound:
        # AGENTS.md rule 6: bar0.restore() writes PCI COMMAND + BAR0; doing
        # that under a bound driver has corrupted later GSP boots.
        return {"error": f"driver '{bound}' is bound to {target} — every glitch "
                "attempt reprograms PCI COMMAND/BAR0 via bar0.restore(), which "
                "corrupts GSP boots under a bound driver. Unload it from the "
                "Drivers tab first."}
    params = {
        "bdf": target,
        # task 231: the mode rides params so /api/glitch/status (and the
        # observer's mode badge) can name WHAT this run was — classify,
        # burn, fast — after the fact, not just while it runs.
        "mode": str(body.get("mode") or "classify"),
        # G13/S6 (143 sweep): a finished campaign is SLOT/session state,
        # but the guide's step-5/settled gates are CHIP-scoped. Stamp the
        # chip witness captured NOW (forced fresh read) so
        # /api/glitch/status can prove WHICH card this campaign burned —
        # a swap after finish must never leave the new chip reading
        # "burns verified" off the previous occupant's campaign.
        "chip": live_chip(target, force=True)[0],
        "adaptive": bool(body.get("adaptive")),
        "min_v": max(int(body.get("min_v", 300)), 200),
        "max_v": min(int(body.get("max_v", 380)), 500),
        "v_dip": int(body.get("v_dip", 354)),
        "pulses": int(body.get("pulses", 3)),
        "pw": int(body.get("pw", 198)),
        "gap": int(body.get("gap", 150)),
        "delay": int(body.get("delay", 117)),
        # dip timing vs PEX_RST release; -60 = our proven pre-release regime,
        # +50 = The Lab in-window claim (unverified on our silicon).
        "t_dip": int(body.get("t_dip", -60)),
        # rail level between and after the dips; stock is 787.5 mV
        "v_restore": int(body.get("v_restore", 750)),
        # adaptive only: give the short single pulse regular turns
        "short_pulse": bool(body.get("short_pulse", True)),
        "max_attempts": min(int(body.get("max_attempts", 100)), 2000),
        # Mandatory inter-shot VRM rest (see campaign_worker loop tail);
        # clamped 0-120 s. Echoed back in /api/glitch/status params.
        "cooldown_s": min(max(float(body.get("cooldown_s", 1.0)), 0.0),
                          120.0),
        "port": body.get("port", "/dev/ttyACM0"),
        # rail scope: capture the NVVDD ADC trace after each shot (needs an
        # ADC/DEBUG firmware; silently ignored otherwise)
        "trace": bool(body.get("trace")),
        # Goldilocks keeps the window open unless the caller explicitly asks
        # for the classic always-revert behaviour (misses/stops always revert).
        "no_revert": bool(body.get("no_revert", True)),
        # explicit user confirm: proceed despite an unresolved
        # command_may_be_issued in the burn journal
        "ack_uncertain": bool(body.get("ack_uncertain")),
    }
    if not (200 <= params["v_dip"] <= 500):
        # the firmware clamps pulses/pw/gap but not vd — a fat-fingered
        # 3540 would command 3.54 V on a ~0.7 V rail. Refuse loudly.
        return {"error": f"v_dip {params['v_dip']} mV outside 200-500 — "
                "refusing (check for a typo)"}
    if not (500 <= params["v_restore"] <= 787):
        return {"error": f"v_restore {params['v_restore']} mV outside 500-787 "
                "— refusing (the card's stock level is 787.5 mV)"}
    if params["adaptive"] and params["min_v"] >= params["max_v"]:
        return {"error": f"adaptive range invalid: min_v {params['min_v']} >= "
                f"max_v {params['max_v']}"}
    records = []
    if body.get("mode") == "burn":
        recs = body.get("records", [])
        token = body.get("token")
        if not recs:
            return {"error": "burn mode needs at least one record "
                             "(set + check the burn payload first)"}
        if not (token and ARM["token"] == token and time.time() < ARM["expires"]):
            return {"error": "burn mode requires a valid arm token "
                             "(type BURN in the burn panel, 120s TTL)"}
        idgate = die_id_gate(params["bdf"], str(body.get("dump") or ""))
        if not idgate.get("ok"):
            return {"error": "identity gate: " + idgate.get("error", "failed")}
        for rec in recs:
            try:
                row = int(rec["row"])
                value = int(str(rec["value"]), 0)
                old = int(str(rec.get("old", "0")), 0)
                kind = str(rec.get("kind", "ff"))
            except (KeyError, ValueError):
                return {"error": f"bad record: {rec}"}
            if kind not in ("ff", "direct", "iff"):
                return {"error": f"row {row}: unknown record kind {kind!r}"}
            if (not (0 <= row <= 487 or
                     (kind == "iff" and 488 <= row <= 511)) or
                    not (0 <= value <= 0xFFFFFFFF)):
                return {"error": f"record out of range: row {row}"}
            if (value & old) != old or value == old:
                return {"error": f"row {row}: not a pure 0->1 transition"}
            records.append({"row": row, "value": value, "old": old,
                            "kind": kind})
            if rec.get("mirror"):
                m = row + 1 if row % 2 == 0 else row - 1
                records.append({"row": m, "value": value, "old": old,
                                "kind": kind})
        verr = validate_burn_queue(params["bdf"], records)
        if verr:
            return verr
    glitch_stop.clear()
    with glitch_lock:
        if GLITCH["running"]:        # re-check: validation above released the
            return {"error": "campaign already running"}  # lock for seconds
        GLITCH.update({"running": True, "log": [], "stats": {}, "params": params,
                       "error": None, "finished": None, "result": None,
                       "window_held": False,
                       # task 231: run id — the observer strip's elapsed
                       # timer + post-finish rate read this, never dates
                       # scraped from log text.
                       "started": datetime.now().isoformat(timespec="seconds")})
    t = threading.Thread(target=campaign_worker, args=(params, records), daemon=True)
    with glitch_lock:
        GLITCH["thread"] = t
    t.start()
    glog(f"campaign started — target {params.get('bdf', CFG['bdf'])} "
         f"v_dip={params['v_dip']} pulses={params['pulses']} "
         f"pw={params['pw']} gap={params['gap']} delay={params['delay']} "
         f"t_dip={params['t_dip']} "
         f"max={params['max_attempts']} cooldown={params['cooldown_s']:g}s "
         f"mode={body.get('mode', 'classify')}")
    return {"started": True, "params": params, "records": len(records)}


def _store_trace(raw, n, v_dip, outcome):
    """Downsample a raw ADC dump to <=800 mV points for the UI scope."""
    if not raw:
        return
    step = max(1, len(raw) // 800)
    data = [round(x * 3300.0 / 4095.0, 1) for x in raw[::step]]
    with trace_lock:
        TRACE["seq"] += 1
        TRACE["meta"] = {"shot": n, "v": v_dip, "outcome": outcome,
                         "sample_ns": ADC.get("sample_ns") or 639.8,
                         "step": step, "n": len(data), "t": time.time()}
        TRACE["data"] = data


def _stream_reader(card):
    """Pump 16-bit LE stream bytes into the ring until stopped."""
    buf = b""
    try:
        while STREAM["on"]:
            chunk = card.s.read(4096)
            if not chunk:
                continue
            buf += chunk
            n = len(buf) - (len(buf) & 1)
            if n < 2:
                continue
            vals = struct.unpack(f"<{n // 2}H", buf[:n])
            buf = buf[n:]
            now = time.time()
            with ring_lock:
                for v in vals:
                    RING.append((now, v * 3300.0 / 4095.0))
                    RING_SEQ[0] += 1
                cutoff = now - RING_MAX_S
                drop = 0
                while drop < len(RING) and RING[drop][0] < cutoff:
                    drop += 1
                if drop:
                    del RING[:drop]
    except Exception as e:
        glog(f"stream reader ended: {e}")


def adc_stream_start_api(body):
    hz = int(body.get("hz", 1000))
    with glitch_lock:
        if GLITCH["running"]:
            return {"error": "campaign running — stop it first (shared serial)"}
    with stream_lock:
        if STREAM["on"]:
            _stream_stop_locked()
        port = (body.get("port")
                or (GLITCH.get("params") or {}).get("port")
                or "/dev/ttyACM0")
        try:
            from ..glitch import Card
            with card_lock:
                card = Card(port)
            card.s.reset_input_buffer()
            card.s.write(f"S {hz}\n".encode())
            card.s.flush()
            # byte-wise header read: the byte after the \n is sample byte 0,
            # so the binary framing is aligned by construction
            hdr = b""
            t0 = time.time()
            while not hdr.endswith(b"\n") and time.time() - t0 < 3:
                hdr += card.s.read(1)
            if b"stream start" not in hdr:
                card.close()
                return {"error": f"firmware did not start stream: {hdr!r}"}
        except Exception as e:
            print(f"stream start failed (raw): {e}", file=sys.stderr)
            return {"error": humanize_pico_port_error(e, port)}
        with ring_lock:
            RING.clear()
            RING_SEQ[0] = 0
        STREAM.update(on=True, hz=hz, card=card)
        th = threading.Thread(target=_stream_reader, args=(card,), daemon=True)
        STREAM["thread"] = th
        th.start()
        return {"streaming": True, "hz": hz,
                "header": hdr.decode(errors="replace").strip()}


def _stream_stop_locked():
    STREAM["on"] = False
    card, th = STREAM["card"], STREAM["thread"]
    try:
        if card:
            card.s.write(b"s")
            card.s.flush()
    except Exception:
        pass
    if th:
        th.join(timeout=2)
    try:
        if card:
            card.close()
    except Exception:
        pass
    STREAM.update(card=None, thread=None, hz=None)


def adc_stream_stop_api():
    with stream_lock:
        if not STREAM["on"]:
            return {"streaming": False}
        _stream_stop_locked()
        return {"streaming": False}


def adc_stream_poll_api(qs):
    try:
        since = int(qs.get("since", ["0"])[0])
    except ValueError:
        since = 0
    with ring_lock:
        seq = RING_SEQ[0]
        if since < 0 or since > seq:
            since = 0
        base = seq - len(RING)
        idx = max(since - base, 0)
        pts = list(RING[idx:])
    if len(pts) > 4000:
        pts = pts[::len(pts) // 4000 + 1]
    return {"on": STREAM["on"], "hz": STREAM["hz"], "seq": seq, "now": time.time(),
            "samples": [[round(t, 3), round(v, 1)] for t, v in pts]}


def humanize_pico_port_error(e, port):
    """task-231d: the raw pyserial str(e) ('[Errno 2] could not open port
    /dev/ttyACM0: ...') must never ride an API payload — every machine
    WITHOUT a pico would render it verbatim on a visible surface (the
    BAN-* legs are the law). Callers glog the raw exception and show this
    human sentence instead."""
    if isinstance(e, OSError) or "could not open port" in str(e):
        return (f"pico serial port unavailable ({port}) — "
                "connect the pico and reload")
    return "pico serial probe failed — see the campaign log for details"


def adc_probe_api():
    """Idle-time capability probe: ask the pico firmware what it has.

    task 231 FIX3: replicate the campaign banner sequence (@q, @F 1000000,
    v) — a bare 'v' answers empty on some firmwares and used to demote a
    real ADC to present=false. Honesty rule: an EMPTY answer or a probe
    ERROR keeps the previous ADC state and adds an 'error' field; present
    flips false ONLY on a valid non-empty banner that genuinely lacks the
    sample_ns/nvvdd tokens (the Dec-16 'clk=150 MHz' banner is exactly
    that case — a real no-ADC firmware, not a probe artifact)."""
    with glitch_lock:
        if GLITCH["running"]:
            return dict(ADC)
    if STREAM["on"]:
        return {**ADC, "streaming": True}
    port = (GLITCH.get("params") or {}).get("port", "/dev/ttyACM0")
    try:
        from ..glitch import Card
        with card_lock:
            with Card(port) as card:
                card.cmd("@q", 0.3)
                card.cmd("@F 1000000", 0.3)
                banner = card.cmd("v", 0.5).strip()
    except Exception as e:
        # raw exception to the SERVER log only — glog feeds the on-screen
        # campaign log (a visible surface; the BAN-* legs are the law)
        print(f"adc idle probe failed (raw): {e}", file=sys.stderr)
        return {**ADC, "error": humanize_pico_port_error(e, port)}
    if not banner:
        return {**ADC, "error": "empty firmware banner — previous ADC state kept"}
    m_ns = re.search(r"sample_ns=([\d.]+)", banner)
    m_nv = re.search(r"nvvdd=(-?[\d.]+)", banner)
    ADC["present"] = bool(m_ns or m_nv)
    ADC["sample_ns"] = float(m_ns.group(1)) if m_ns else None
    ADC["nvvdd"] = float(m_nv.group(1)) if m_nv else None
    return dict(ADC)


def _elapsed_s(started, finished=None):
    """Seconds a campaign has run, on this machine's own clock (the browser
    may sit in another time zone)."""
    try:
        end = datetime.fromisoformat(finished) if finished else datetime.now()
        return max(0, int((end - datetime.fromisoformat(started)).total_seconds()))
    except (TypeError, ValueError):
        return None


def glitch_status():
    with glitch_lock:
        return {"running": GLITCH["running"], "stats": GLITCH["stats"],
                "error": GLITCH["error"], "finished": GLITCH["finished"],
                "started": GLITCH.get("started"),
                "elapsed_s": _elapsed_s(GLITCH.get("started"),
                                        None if GLITCH["running"]
                                        else GLITCH["finished"]),
                "result": GLITCH["result"], "params": GLITCH["params"],
                "window_held": GLITCH.get("window_held", False),
                "adc": dict(ADC), "trace_seq": TRACE["seq"],
                "log": GLITCH["log"][-120:]}


def vrm_revert_now(body):
    """Manual safety valve: hand PMBus control back after a HELD Goldilocks
    window (or any handed-off state) without a cold boot. Only valid when no
    campaign owns the pico serial."""
    with glitch_lock:
        if GLITCH["running"]:
            return {"error": "campaign running — it reverts on its own when "
                             "it ends; press Stop first"}
    if CFG["mock"]:
        return {"reverted": "mock"}
    port = (body.get("port") or (GLITCH.get("params") or {}).get("port")
            or "/dev/ttyACM0")
    try:
        from ..glitch import Card
        card = Card(port)
    except Exception as e:
        return {"error": f"cannot open pico serial {port}: {e}"}
    try:
        reply = str(card.revert()).strip()
        glog(f"manual VRM revert issued via /api/revert: {reply}")
        with glitch_lock:
            GLITCH["window_held"] = False
        return {"reverted": True, "reply": reply}
    except Exception as e:
        return {"error": f"revert failed: {e}"}
    finally:
        try:
            card.close()
        except Exception:
            pass


# ---------------------------------------------------------------- ports + gpus
PICO_VID = "0x2e8a"   # Raspberry Pi Ltd — what the pico (RP2350) enumerates as


def _tty_usb_ids(tty, sysfs_tty_dir="/sys/class/tty"):
    """(vid, vendor, product) for a tty, or (None, None, None). Walks up from
    the resolved /sys/class/tty/<tty>/device reading uevent files: usb
    interface nodes carry PRODUCT=<vid>/<product>/<bcd> (usb-serial port
    nodes carry VID= directly), and the usb device node at the top adds
    MANUFACTURER=/PRODUCTNAME= — the walk stops there. Any unreadable level
    yields (None, None, None) — a missing vid must never hide a port that
    is present."""
    vid = vendor = product = None
    path = os.path.realpath(os.path.join(sysfs_tty_dir, tty, "device"))
    for _ in range(8):   # tty → usb interface → usb device is 2 hops; cap it
        try:
            with open(os.path.join(path, "uevent"),
                      encoding="utf-8", errors="replace") as f:
                lines = f.read().splitlines()
        except OSError:
            lines = []
        at_usb_device = False
        for line in lines:
            key, _, val = line.partition("=")
            val = val.strip()
            if key == "DEVTYPE" and val == "usb_device":
                at_usb_device = True   # last word on ids — stop after this node
            elif vid is None and key == "VID" and len(val) == 4:
                vid = "0x" + val.lower()
            elif vid is None and key == "PRODUCT" and "/" in val:
                vid = "0x" + val.split("/", 1)[0].lower()
            elif key == "MANUFACTURER" and vendor is None:
                vendor = val
            elif key == "PRODUCTNAME" and product is None:
                product = val
        if at_usb_device:
            return vid, vendor, product
        parent = os.path.dirname(path)
        if parent == path:
            break
        path = parent
    return vid, vendor, product


def serial_ports(dev_dir="/dev", sysfs_tty_dir="/sys/class/tty"):
    """Serial devices present on this host (for the pico port selector).
    Each entry carries vid/vendor/product from sysfs and pico: True when the
    vid is Raspberry Pi's or the by-id name names Raspberry Pi. default is
    the first Pico, else the first device, else None — never a phantom port
    that isn't there."""
    ports = []
    for pat in ("ttyACM*", "ttyUSB*"):
        for p in sorted(glob.glob(os.path.join(dev_dir, pat))):
            vid, vendor, product = _tty_usb_ids(os.path.basename(p),
                                                sysfs_tty_dir)
            ports.append({"path": p, "vid": vid, "vendor": vendor,
                          "product": product})
    byid = {}
    for p in glob.glob(os.path.join(dev_dir, "serial/by-id/*")):
        try:
            byid[os.path.realpath(p)] = os.path.basename(p)
        except OSError:
            pass
    for entry in ports:
        entry["byid"] = byid.get(os.path.realpath(entry["path"]))
        entry["pico"] = (entry["vid"] == PICO_VID or
                         "raspberry" in (entry["byid"] or "").lower())
    default = next((p["path"] for p in ports if p["pico"]),
                   ports[0]["path"] if ports else None)
    out = {"ports": ports, "default": default}
    if ports and not any(p["pico"] for p in ports):
        out["note"] = ("no Raspberry Pi device found — showing other "
                       "serial ports")
    return out


def gpu_state(bdf):
    """Pure-read Goldilocks approximation for one GPU (4 of the 5 checks;
    the DSOV_SET writeback check needs a write and is skipped here — the burn
    guards re-verify everything before any CMD_WRITE)."""
    path = f"/sys/bus/pci/devices/{bdf}/resource0"
    barwindow.check_open()
    require_link(bdf)
    f = os.open(path, os.O_RDONLY | os.O_SYNC | os.O_CLOEXEC)   # pure read
    try:
        mm = mmap.mmap(f, fd.MAP_SIZE, mmap.MAP_SHARED, mmap.PROT_READ)
        try:
            def rd(o):
                return struct.unpack_from("<I", mm, o)[0]
            ctrl = rd(FUSECTRL)
            if ctrl == 0xFFFFFFFF:
                return {"error": "BAR0 unreadable (link down / mid-glitch)"}
            if (ctrl & 0xFFFF0000) == 0xBADF0000:
                # poisoned fuse controller: further BAR0 reads on such a
                # card are a host-hang risk — stop at this one register
                # (persists until a POWER CYCLE)
                return {"error": f"fuse controller poisoned "
                                 f"(FUSECTRL 0x{ctrl:08x})",
                        "poisoned": True}
            dsov = rd(DSOV) & 1
            crc = (rd(CRC_STATUS) & 0xFF) == 0x55
            priv = rd(PRIV_MASK) == 0xFFFFFFFF
            fpf = rd(0x824314) != 0xFFFFFFFF
            return {"dsov": dsov, "crc_ok": crc, "priv_open": priv,
                    "fpf_readable": fpf,
                    "goldilocks": dsov == 0 and crc and priv and fpf}
        finally:
            mm.close()
    finally:
        os.close(f)


def nvidia_gpu_bdfs():
    """Every NVIDIA GPU nvidia-smi sees (any architecture), as
    {bdf, name}. nvidia-smi reports 8-hex-digit domains; normalise."""
    out = sh(["nvidia-smi", "--query-gpu=pci.bus_id,name",
              "--format=csv,noheader"], timeout=10) or ""
    res = []
    for line in out.splitlines():
        p = [x.strip() for x in line.split(",")]
        if len(p) < 2:
            continue
        m = re.match(r"^([0-9A-Fa-f]{4,8}):([0-9A-Fa-f]{2}:[0-9A-Fa-f]{2}\.[0-9])$",
                     p[0])
        if m:
            res.append({"bdf": (m.group(1)[-4:] + ":" + m.group(2)).lower(),
                        "name": p[1]})
    return res


def _hotspot(hottest, average, core):
    """GA100 thermal block: 0x20470 is the hottest on-die sensor, 0x20474 the
    average that the driver reports as the core temperature. Measured on a real
    card at idle, under load and cooling. (0x2046c, used for this on other
    chips, is only a fixed 25 degrees added here.) Returns None unless both
    are valid and agree with the driver."""
    if hottest >> 28 != 4 or average >> 28 != 4:
        return None
    hot, avg = (hottest & 0xFFFF) / 256, (average & 0xFFFF) / 256
    try:
        if abs(avg - float(core)) > 6 or not avg - 1 <= hot <= 125:
            return None
    except (TypeError, ValueError):
        return None
    return str(round(hot))


def gpu_hotspot(bdf, core):
    try:
        barwindow.check_open()
        f = os.open(f"/sys/bus/pci/devices/{bdf}/resource0",
                    os.O_RDONLY | os.O_SYNC | os.O_CLOEXEC)
        try:
            m = mmap.mmap(f, 0x1000, mmap.MAP_SHARED, mmap.PROT_READ,
                          offset=0x20000)
        finally:
            os.close(f)
        try:
            return _hotspot(struct.unpack_from("<I", m, 0x470)[0],
                            struct.unpack_from("<I", m, 0x474)[0], core)
        finally:
            m.close()
    except (OSError, ValueError):
        return None


def gpu_memory_clock(bdf, told):
    """The memory clock the card really runs at. The driver keeps reporting
    the normal clock after it was raised, so take the card's own setting when
    that is higher."""
    try:
        barwindow.check_open()
        mem = overclock.memory_clock(bdf)
        overclock.note_memory_clock(bdf, mem)
        if mem and mem["stable"] and int(told) < mem["mhz"] <= \
                overclock.MAX_MULT * overclock.MHZ:
            return str(mem["mhz"])
    except (OSError, ValueError, TypeError):
        pass
    return told


def gpu_stats():
    """{bdf: readings} for every GPU the driver sees, in one query. Never
    call it while the driver is absent: nvidia-smi would load it."""
    names, out = _gpu_query(first=["pci.bus_id"])
    res = {}
    for line in out.splitlines():
        v = [x.strip() for x in line.split(",")]
        m = re.match(r"^[0-9A-Fa-f]*([0-9A-Fa-f]{4}:[0-9A-Fa-f]{2}:"
                     r"[0-9A-Fa-f]{2}\.[0-9])$", v[0])
        if m and len(v) == len(names):
            res[m.group(1).lower()] = dict(zip(names[1:], v[1:]))
    return res


def gpus_all():
    """All GPUs on this host: every NVIDIA GPU (nvidia-smi) plus every
    GA100 on the PCI bus (driverless ones included — those are fuse
    targets even when nvidia-smi cannot see them)."""
    if CFG["mock"]:
        return {"gpus": [{"bdf": CFG["bdf"], "name": "mock", "ga100": True}],
                "default": CFG["bdf"]}
    out = {}
    for bdf in (fd.find_ga100s() or []):
        out[bdf] = {"bdf": bdf, "name": None, "ga100": True}
    if not os.path.exists("/sys/module/nvidia"):
        pass    # nvidia-smi would auto-load the driver — skip (see gpu_info)
    else:
        for bdf, st in gpu_stats().items():
            e = out.setdefault(bdf, {"bdf": bdf, "name": None,
                                     "ga100": False})
            e["name"], e["stats"] = st["name"], st
            if e["ga100"]:
                st["clocks.mem"] = gpu_memory_clock(bdf, st["clocks.mem"])
                st["temperature.hotspot"] = gpu_hotspot(
                    bdf, st["temperature.gpu"])
                e.update(hbm_probe.live_details(bdf))
    for bdf, e in out.items():
        e["driver"] = driver_of(bdf)
    return gpus_response(sorted(out.values(), key=lambda e: e["bdf"]))


def gpu_list():
    """All GA100 GPUs on this host with their live Goldilocks state."""
    if CFG["mock"]:
        try:
            with open(CFG["mock"]) as f:
                d = json.load(f)
        except Exception:
            d = {}
        e = {"bdf": d.get("bdf", CFG["bdf"]), "driver": "mock"}
        e["serial"], e["serial_source"] = card_serial(CFG["bdf"])
        # rail identity carries the CHIP too (130 row 1): mock reads the
        # mock json's own rows — no card, no lock
        try:
            e["chip"], e["chip_source"] = live_chip(CFG["bdf"])
        except Exception:
            e["chip"] = None
        e.update(mock_gpu_state(d))
        return {"gpus": [e], "default": CFG["bdf"]}
    # detected cards only — never probe a configured BDF that isn't there
    bdfs = fd.find_ga100s()
    out = []
    if card_lock.acquire(timeout=2.0):
        try:
            for bdf in bdfs:
                e = {"bdf": bdf, "driver": driver_of(bdf)}
                bound = bool(e["driver"] and "nvidia" in e["driver"])
                if bound:
                    # raw BAR0 reads against a GSP-driven card can wedge it
                    # (same policy as the poller) — skip state + serial
                    e.update({"dsov": None, "goldilocks": False,
                              "note": "nvidia bound — BAR0 state read "
                                      "skipped (unload stack to probe)"})
                else:
                    try:
                        e.update(gpu_state(bdf))
                    except Exception as ex:
                        e.update({"error": str(ex), "goldilocks": False,
                                  "dsov": None})
                e["serial"], e["serial_source"] = card_serial(bdf)
                out.append(e)
        finally:
            card_lock.release()
    else:
        res = gpus_response(out)
        res["error"] = "card busy (campaign or dump in progress)"
        return res
    return gpus_response(out)


def valid_bdf(bdf):
    """A BDF the console may act on: GA100 silicon DETECTED on this host.
    CFG["bdf"] alone never qualifies — a pinned BDF whose card is gone can
    belong to any other function (ghost-BDF incident, 2026-11-23)."""
    return CFG["mock"] or bdf in fd.find_ga100s()


def effective_bdf(detected):
    """The BDF the console actually targets. Mock mode: the mock card.
    Otherwise CFG["bdf"] when that card is present in `detected` (BDF
    strings, or dicts with "bdf" and optionally a "ga100" flag — GA100
    entries preferred), else the first detected GA100: the card can move
    slots between boots while the unit file keeps the old --bdf. None
    when no GA100 is present."""
    if CFG["mock"]:
        return CFG["bdf"]
    entries = [(d.get("bdf"), d.get("ga100", True))
               if isinstance(d, dict) else (d, True) for d in detected]
    entries = [e for e in entries if e[0]]
    if any(b == CFG["bdf"] for b, _ in entries):
        return CFG["bdf"]
    return next((b for b, ga in entries if ga),
                entries[0][0] if entries else None)


def default_note(eff):
    """Honest note when the console follows a card other than the
    configured one; None when no fallback happened."""
    if CFG["mock"] or CFG["bdf"] is None or eff == CFG["bdf"]:
        return None
    return (f"configured BDF {CFG['bdf']} not present — following {eff}"
            if eff else
            f"configured BDF {CFG['bdf']} not present — no GA100 detected")


def gpus_response(gpus):
    """GPU-list payload: detected cards + dynamic default + honest note
    when the default follows a card other than the configured one."""
    eff = effective_bdf(gpus)
    res = {"gpus": gpus, "default": eff}
    note = default_note(eff)
    if note:
        res["default_note"] = note
    return res


# ---------------------------------------------------------------- drivers
def driver_state():
    # follow the card that is actually present (see effective_bdf)
    eff = effective_bdf(fd.find_ga100s())
    bdf = eff or CFG["bdf"]
    loaded = [l.split()[0] for l in sh(["lsmod"]).splitlines()
              if l.startswith(("nvidia", "nouveau"))]
    version = sh(["modinfo", "-F", "version", "nvidia"]) or ""
    bl_files = sorted(f for f in os.listdir("/etc/modprobe.d")
                      if re.search(r"nvidia|nouveau|vfi|cmp", f))
    our_bl = os.path.exists(BLACKLIST_FILE)
    res = {"bdf": bdf, "bound": driver_of(bdf), "loaded": loaded,
           "version": version, "blacklist_active": our_bl,
           "blacklist_file": BLACKLIST_FILE,
           "other_modprobe_d": [f for f in bl_files
                                if f != os.path.basename(BLACKLIST_FILE)]}
    note = default_note(eff)
    if note:
        res["default_note"] = note
    return res


OC: dict = {"running": False, "op": None, "lines": [], "ok": None,
            "error": None, "step": None}
_oc_lock = threading.Lock()
OC_OPS = ("overrides_install", "overrides_remove", "core", "core_reset",
          "memory", "memory_reset", "startup_on", "startup_off",
          "memlock_install", "memlock_remove", "benchmark", "stress")
_stress: "stress.Runner | None" = None      # the test that is running


def _oc_file(name, value=None):
    """Read, or with a value save, one of the overclock tab's small files."""
    p = os.path.join(CFG["state_dir"], f"overclock_{name}.json")
    if value is not None:
        overclock._write(p, json.dumps(value))
        return value
    try:
        with open(p) as f:
            return json.load(f)
    except (OSError, ValueError):
        return [] if name == "log" else {}


def _oc_applied(serial, change=None):
    """What this console applied to a card since the computer started; these
    are the only settings that may be saved for startup."""
    boot = overclock._read("/proc/sys/kernel/random/boot_id").strip()
    d = _oc_file("applied")
    if d.get("boot") != boot:
        d = {"boot": boot, "cards": {}}
    if change is not None:
        d["cards"].setdefault(serial, {}).update(change)
        _oc_file("applied", d)
    return d["cards"].get(serial) or {}


def _oc_cards(nv):
    out = []
    for bdf in fd.find_ga100s():
        if driver_of(bdf) != "nvidia":
            continue
        try:
            c = overclock.read_card(nv, bdf)
        except overclock.OcError as e:
            c = {"bdf": bdf, "error": str(e)}
        else:
            c["applied"] = _oc_applied(c["serial"])
            c["startup"] = overclock.saved().get(c["serial"])
        out.append(c)
    return out


def oc_status():
    """GET /api/oc: every GA100 card the driver runs, with limits, current
    values, saved settings, the running job and recent actions."""
    with _oc_lock:
        job = {**OC, "lines": OC["lines"][-12:]}
    out = {"cards": [], "job": job, "presets": _oc_file("presets"),
           "log": _oc_file("log")[-30:], "note": None,
           "max_offset": overclock.MAX_OFFSET, "mhz": overclock.MHZ,
           "min_driver": overclock.MIN_DRIVER,
           "max_mult": overclock.MAX_MULT, "memlock": None,
           "power_choices": overclock.POWER_CHOICES,
           "bench": _oc_file("bench"), "stress": _oc_file("stress"),
           "stress_minutes": stress.MINUTES}
    if CFG["mock"]:
        return {**out, "note": "Not available in the demo."}
    if barwindow.PAUSED.is_set():
        return {**out, "note": "The cards are being detected again."}
    out["memlock"] = {**memunlock.status(), "cards": memunlock.supported(),
                      "obstacle": memunlock.obstacle(
                          barwindow.startup_enabled())}
    try:
        with overclock.Nvml() as nv:
            out["cards"] = _oc_cards(nv)
    except overclock.OcError as e:
        out["note"] = f"Overclocking needs the driver: {e}."
    if not out["cards"] and not out["note"]:
        out["note"] = "The NVIDIA driver is not running a GA100 card."
    return out


def _oc_in_use(bdf):
    out = sh(["nvidia-smi", "-i", bdf, "--query-compute-apps=pid",
              "--format=csv,noheader"], timeout=15) or ""
    return [x.strip() for x in out.splitlines() if x.strip().isdigit()]


def _bench(c, log):
    """Measure one card and keep the last ten results of each card, with the
    settings they were made with."""
    log(f"Measuring {c['bdf']}. This takes about 10 seconds.")

    def step(*at):
        with _oc_lock:
            OC["step"] = at
    r = benchmark.run(c["bdf"], step)
    mem = overclock.memory_clock(c["bdf"])
    r.update(t=datetime.now().isoformat(timespec="seconds"),
             offset=(c["offset"] or {}).get("cur"), limit=c["power_limit"],
             mem=mem and mem["mhz"])
    r["max"] = benchmark.limits(r, r["mem"])
    d = _oc_file("bench")
    d[c["serial"]] = (d.get(c["serial"], []) + [r])[-10:]
    _oc_file("bench", d)
    if r["wrong"]:
        raise overclock.OcError(
            f"the card computed {r['wrong']} wrong results. Lower the core "
            "offset or the memory clock")


def _stress_run(c, body, log):
    """Run one stress test and keep the last twenty results of each card,
    with the settings they were made with."""
    global _stress
    kind, minutes = body["kind"], body["minutes"]
    name = "Memory test" if kind == "memory" else "Full load test"
    log(f"{name} on {c['bdf']} for {minutes} minute" + "s" * (minutes != 1))

    def tell(now):
        with _oc_lock:
            OC["live"] = now
    with _oc_lock:
        if OC.get("cancel"):
            raise overclock.OcError("stopped before it began")
        _stress = stress.Runner(kind, c["bdf"], minutes)
    try:
        r = _stress.run(tell)
    except benchmark.BenchError as e:
        r = {"kind": kind, "minutes": minutes, "failed": str(e)}
    finally:
        _stress = None
    good, text = (False, r["failed"]) if r.get("failed") \
        else stress.verdict(r)
    try:
        mem = overclock.memory_clock(c["bdf"])
    except (OSError, ValueError):
        mem = None
    r.update(t=datetime.now().isoformat(timespec="seconds"), good=good,
             text=text, offset=(c["offset"] or {}).get("cur"),
             power_limit=c["power_limit"], mem=mem and mem["mhz"])
    d = _oc_file("stress")
    d[c["serial"]] = (d.get(c["serial"], []) + [r])[-20:]
    _oc_file("stress", d)
    log(f"Result: {text}")
    if good is False:
        raise overclock.OcError(text)


def _oc_run(op, body, log):
    O = overclock
    if op == "memlock_install":
        memunlock.install(barwindow.startup_enabled(), log)
        err = barwindow.startup_on()    # the job must know the extra step
        if err:
            memunlock.remove()
            raise O.OcError(err)
        log("Installed. It starts working after a cold restart.")
        return
    if op == "memlock_remove":
        memunlock.remove()
        return
    with O.Nvml() as nv:
        cards = [c for c in _oc_cards(nv) if not c.get("error")]
        if op == "overrides_install":
            if O.driver_too_old(nv.driver()):
                raise O.OcError(
                    f"the ROM overrides need NVIDIA driver {O.MIN_DRIVER} or "
                    f"newer, and this computer runs {nv.driver()}. Nothing "
                    "was changed")
            got = O.install({c["bdf"]: c["vbios"] for c in cards}, log,
                            body["watts"])
            log(f"Installed for {len(got)} card" + "s" * (len(got) != 1))
            return
        if op == "overrides_remove":
            O.remove(log)
            return
        if body.get("bdf") != "all":
            cards = [c for c in cards if c["bdf"] == body.get("bdf")]
        if not cards:
            raise O.OcError("choose a card first")
        failed = []
        for c in cards:
            b = c["bdf"]
            try:
                if op in ("memory", "memory_reset", "benchmark", "stress") \
                        and _oc_in_use(b):
                    raise O.OcError("a program is using this card; stop it "
                                    "first")
                if op == "core":
                    v = {k: int(body[k]) for k in ("offset", "clock", "power")}
                    O.apply_core(nv, b, **v)
                    _oc_applied(c["serial"], v)
                elif op == "core_reset":
                    O.reset_core(nv, b)
                    _oc_applied(c["serial"], {
                        "offset": 0, "clock": 0, "power": c["power_default"]})
                elif op == "memory":
                    _oc_applied(c["serial"], {"mult": None})
                    O.tune_memory(nv, b, int(body["mult"]),
                                  int(body["sweeps"]), log)
                    _oc_applied(c["serial"], {"mult": int(body["mult"])})
                elif op == "memory_reset":
                    O.set_memory_clock(b, c["mem_stock"])
                    _oc_applied(c["serial"], {"mult": None})
                elif op == "benchmark":
                    _bench(c, log)
                elif op == "stress":
                    _stress_run(c, body, log)
                elif op == "startup_off":
                    O.startup_set(c["serial"], None)
                elif op == "startup_on":
                    a = _oc_applied(c["serial"])
                    if "offset" not in a and not a.get("mult"):
                        raise O.OcError("apply the settings first, then save "
                                        "them")
                    O.startup_set(c["serial"], {
                        "offset": a.get("offset", 0),
                        "clock": a.get("clock", 0),
                        "power": a.get("power", c["power_limit"]),
                        "mult": a.get("mult")})
                log(f"{b}: done")
            except (O.OcError, benchmark.BenchError, OSError) as e:
                failed.append(f"{b}: {e}")
                log(failed[-1])
        if failed:
            raise O.OcError("; ".join(failed))


def oc_api(body):
    """POST /api/oc {op, bdf|"all", confirm, ...}. Work runs in the
    background; GET /api/oc shows it."""
    op, name = body.get("op"), str(body.get("name") or "").strip()
    if op in ("preset_save", "preset_delete"):
        d = _oc_file("presets")
        if not re.fullmatch(r"[\w .+-]{1,30}", name):
            return {"error": "use a short name with letters and numbers"}
        d.pop(name, None)
        if op == "preset_save":
            try:
                d[name] = {k: int(body[k]) for k in
                           ("offset", "clock", "power", "mult")}
            except (KeyError, TypeError, ValueError):
                return {"error": "a preset needs all four values"}
        _oc_file("presets", d)
        return {"ok": True}
    if op == "stress_stop":
        with _oc_lock:
            if not (OC["running"] and OC["op"] == "stress"):
                return {"error": "no stress test is running"}
            OC["cancel"] = True
            if _stress:
                _stress.stop()
        return {"ok": True}
    if op not in OC_OPS:
        return {"error": f"unknown op {op!r}"}
    if CFG["mock"]:
        return {"error": "not available in mock mode"}
    if body.get("confirm") is not True:
        return {"error": "confirm required"}
    try:
        for k in {"core": ("offset", "clock", "power"),
                  "memory": ("mult", "sweeps")}.get(op, ()):
            body[k] = int(body[k])
        if op == "memory" and not 1 <= body["sweeps"] <= 20:
            return {"error": "the number of tests must be 1 to 20"}
        if op == "stress":
            body["minutes"] = int(body["minutes"])
            if body.get("kind") not in stress.KINDS \
                    or body["minutes"] not in stress.MINUTES:
                return {"error": "choose one of the listed tests and times"}
            if body.get("bdf") == "all":
                return {"error": "choose one card"}
        if op == "overrides_install":
            body["watts"] = int(body.get("watts", overclock.POWER_STOCK))
            if body["watts"] not in overclock.POWER_CHOICES:
                return {"error": "choose one of the listed power limits"}
    except (KeyError, TypeError, ValueError):
        return {"error": "fill in every field with a whole number"}
    if barwindow.PAUSED.is_set():
        return {"error": "the cards are being detected again — try again in "
                         "a minute"}
    with glitch_lock:
        if GLITCH["running"] or GLITCH.get("window_held"):
            return {"error": "a hunt or burn is active — finish it first"}
    if not _flash_busy.acquire(blocking=False):
        return {"error": "another flash, backup or overclock job is running"}
    with _oc_lock:
        OC.update({"running": True, "op": op, "lines": [], "ok": None,
                   "error": None, "step": None, "live": None,
                   "cancel": False})

    def log(line):
        with _oc_lock:
            OC["lines"].append(line)

    def work():
        err = None
        try:
            _oc_run(op, body, log)
        except Exception as e:      # shown to the reader, never lost
            err = str(e) or type(e).__name__
        finally:
            with _oc_lock:
                OC.update({"running": False, "ok": err is None, "error": err})
                lines = OC["lines"][-20:]
            _flash_busy.release()
        try:
            keep = {k: body[k] for k in ("bdf", "offset", "clock", "power",
                                         "mult", "sweeps", "watts", "kind",
                                         "minutes")
                    if k in body}
            _oc_file("log", (_oc_file("log") + [{
                "t": datetime.now().isoformat(timespec="seconds"), "op": op,
                "with": keep, "error": err, "lines": lines}])[-50:])
        except OSError:
            pass
    threading.Thread(target=work, daemon=True).start()
    return {"ok": True, "started": True}


def syslog_api(q):
    """GET /api/syslog?level=3|4|7&source=all|gpu|kernel|console&boot=0&find=
    &count=: the computer's log, newest first, with secrets masked."""
    if CFG["mock"]:
        return {"lines": [], "boots": [], "kind": None, "more": False,
                "late": False, "note": "Not available in the demo."}
    try:
        level, boot, count = (int(q.get(k, d)) for k, d in (
            ("level", 4), ("boot", 0), ("count", 200)))
    except ValueError:
        return {"error": "choose one of the listed options"}
    return syslog.read(level, q.get("source", "all"), boot,
                       q.get("find", ""), count, fd.find_ga100s())


def memory_window_status():
    """GET /api/memory-window: every GA100 card, whether this computer gave
    it a memory window, and whether the startup job is on."""
    if CFG["mock"]:
        return {"cards": [], "startup": False, "busy": False, "mock": True}
    return {"cards": barwindow.scan(), "startup": barwindow.startup_enabled(),
            "busy": barwindow.PAUSED.is_set()}


def memory_window_api(body):
    """POST /api/memory-window {op: fix|startup_on|startup_off, confirm}.
    fix repairs every affected card in one go; other cards are untouched."""
    if CFG["mock"]:
        return {"error": "not available in mock mode"}
    op = body.get("op")
    if body.get("confirm") is not True:
        return {"error": "confirm required"}
    if op == "startup_off":
        barwindow.startup_off()
        return {"ok": True, "startup": False}
    if op == "startup_on":
        err = barwindow.startup_on()
        return {"error": err} if err else {"ok": True, "startup": True}
    if op != "fix":
        return {"error": f"unknown op {op!r}"}
    names = [c["bdf"] for c in barwindow.scan() if c["problem"]]
    if not names:
        return {"ok": True, "fixed": {}, "failed": {},
                "startup": barwindow.startup_enabled()}
    if not _flash_busy.acquire(blocking=False):
        return {"error": "a flash or backup is running — wait for it to "
                         "finish"}
    locked = False
    try:
        with glitch_lock:
            if GLITCH["running"]:
                return {"error": "a hunt or burn is running — stop it first"}
            if GLITCH.get("window_held"):
                return {"error": "the golden window is open — finish the "
                                 "burn or press Revert VRM first"}
            barwindow.PAUSED.set()
        locked = card_lock.acquire(timeout=30)
        if not locked:
            return {"error": "the card is busy — try again in a minute"}
        # let reads that started before the pause finish; touching a card
        # that is being detached would end the reading program
        for _ in range(50):
            using = barwindow.users(names)
            if not using:
                break
            time.sleep(0.1)
        if using:
            who = ("this console" if using == {os.getpid()} else
                   "another program (PID "
                   + ", ".join(map(str, sorted(using - {os.getpid()}))) + ")")
            return {"error": f"{who} is still reading a card — nothing was "
                             "changed; try again"}
        out = barwindow.fix(log=glog)
    except OSError as e:
        return {"error": f"the memory window could not be changed: {e}"}
    finally:
        if locked:
            card_lock.release()
        barwindow.PAUSED.clear()
        _flash_busy.release()
    if out["fixed"]:
        err = barwindow.startup_on()
        out["startup"] = err is None
        if err:
            out["startup_error"] = err
    if out["failed"]:
        out["error"] = "; ".join(f"{n}: {w}" for n, w in out["failed"].items())
    return out


def driver_users():
    """{pid: program} for every program that has the NVIDIA driver open."""
    out = {}
    for d in glob.glob("/proc/[0-9]*"):
        try:
            if any(os.readlink(x).startswith("/dev/nvidia")
                   for x in glob.glob(d + "/fd/*") if os.path.islink(x)):
                with open(d + "/comm") as f:
                    out[int(os.path.basename(d))] = f.read().strip()
        except OSError:
            continue
    return out


def _driver_users_settled():
    """Users that stay for a while; this page's own short queries do not."""
    seen = driver_users()
    for _ in range(6):
        if not seen:
            break
        time.sleep(0.5)
        now = driver_users()
        seen = {p: n for p, n in seen.items() if p in now}
    return seen


def _service_active(unit):
    return sh(["systemctl", "is-active", unit]) == "active"


def _driver_paused(value=None):
    """Services Unload stopped, to be started again by Load."""
    p = os.path.join(CFG["state_dir"], "driver_paused.json")
    if value is not None:
        overclock._write(p, json.dumps(value))
        return value
    try:
        with open(p) as f:
            return json.load(f)
    except (OSError, ValueError):
        return []


def _resume_services():
    for unit in _driver_paused():
        sh(["systemctl", "start", unit], timeout=60)
    _driver_paused([])


def _modprobe(m):
    # --ignore-install: the block-at-startup file also stops a plain
    # modprobe; this button is the way past it
    return sh(["modprobe", "--ignore-install", m], timeout=120)


def _driver_half_loaded():
    """An error text when a card was detached while programs still hold the
    driver. Closing those programs then crashes the kernel, so nothing may be
    stopped or unloaded in this state."""
    if not os.path.exists("/sys/module/nvidia") \
            or all(driver_of(b) for b in fd.find_ga100s()):
        return None
    users = _driver_users_settled()
    if not users:
        return None
    return ("The driver is only half loaded and still in use by "
            + ", ".join(f"{n} ({p})" for p, n in sorted(users.items()))
            + ". Restart the computer; do not close these programs first, "
              "that can crash it.")


def _driver_unload(stop_desktop):
    """Remove the driver only when nothing uses it. The card is not detached
    first: that left a half-loaded driver whenever a module stayed in use."""
    for bdf in fd.find_ga100s():
        bound = driver_of(bdf)
        if bound and bound != "nvidia":
            try:
                Path(f"/sys/bus/pci/drivers/{bound}/unbind").write_text(bdf)
            except OSError:
                pass
    half = _driver_half_loaded()
    if half:
        return {"error": half}
    loaded = [m for m in MODULES if os.path.exists(f"/sys/module/{m}")]
    if not loaded:
        return {"ok": True, "log": ["The driver is not loaded."]}
    if _service_active("nvidia-persistenced"):
        _driver_paused(sorted({*_driver_paused(), "nvidia-persistenced"}))
        sh(["systemctl", "stop", "nvidia-persistenced"], timeout=60)
    users = _driver_users_settled()
    desktop = bool(users) and _service_active("display-manager")
    if desktop and stop_desktop:
        _driver_paused(sorted({*_driver_paused(), "display-manager"}))
        sh(["systemctl", "stop", "display-manager"], timeout=60)
        time.sleep(1)
        users = _driver_users_settled()
    if users:
        names = ", ".join(f"{n} ({p})" for p, n in sorted(users.items()))
        out = {"error": f"Nothing was unloaded. In use by: {names}."}
        if desktop and not stop_desktop:
            out["needs_desktop_stop"] = True
        else:
            out["error"] += " Close these programs, then try again."
        _resume_services()
        return out
    log, gone = [], []
    for m in loaded:
        for _ in range(6):          # a status query can hold it for a moment
            r = sh(["rmmod", m], timeout=60)
            if not os.path.exists(f"/sys/module/{m}"):
                break
            time.sleep(0.5)
        if os.path.exists(f"/sys/module/{m}"):
            for back in reversed(gone):
                _modprobe(back)
            _resume_services()
            return {"error": f"The driver was not unloaded: {r}", "log": log}
        gone.append(m)
        log.append(f"{m}: unloaded")
    if "display-manager" in _driver_paused():
        log.append("The desktop is off. Load starts it again.")
    return {"ok": True, "log": log}


def _driver_load():
    """Load the driver and make sure every GA100 card is attached to it."""
    cards = fd.find_ga100s()
    half = _driver_half_loaded()
    if half:
        return {"error": half}
    log = []
    r = _modprobe("nvidia")
    if not os.path.exists("/sys/module/nvidia"):
        return {"error": f"The driver did not load: {r or 'no reason given'}"}
    for b in cards:                 # loaded already, but a card was detached
        if driver_of(b) is None:
            try:
                Path("/sys/bus/pci/drivers/nvidia/bind").write_text(b)
            except OSError as e:
                log.append(f"{b}: {e.strerror}")
    for m in ("nvidia_uvm", "nvidia_modeset", "nvidia_drm"):
        r = _modprobe(m)
        if r:
            log.append(f"{m}: {r}")
    smi = sh(["nvidia-smi", "--query-gpu=pci.bus_id,name,memory.total",
              "--format=csv,noheader"], timeout=90)
    _resume_services()
    bad = [b for b in cards
           if driver_of(b) != "nvidia" or b.lower() not in smi.lower()]
    if bad:
        why = [ln for ln in sh(["dmesg"]).splitlines()
               if "NVRM" in ln and "open returning" not in ln][-4:]
        return {"error": "The driver loaded but cannot use "
                         + ", ".join(bad) + ". If it was unloaded before, "
                         "try Unload and Load once more; otherwise do a cold "
                         "restart.", "log": log + why}
    return {"ok": True, "log": log + [ln.split(", ", 1)[-1] + ": ready"
                                      for ln in smi.splitlines()]}


def _blacklist_image(present):
    """Put the changed blacklist into the startup image; None or an error."""
    if not _flash_busy.acquire(blocking=False):
        return "a flash, backup or overclock job is running. Wait for it " \
               "to finish, then press the button again"
    try:
        return overclock.sync_image(BLACKLIST_FILE, present)
    finally:
        _flash_busy.release()


def driver_op_api(body):
    if CFG["mock"]:
        # burn_api/burn_check/vrm_revert_now all refuse in mock; driver ops
        # run real rmmod/modprobe and write /etc/modprobe.d on THIS host.
        return {"error": "driver ops not available in mock mode"}
    op = body.get("op")
    confirm = bool(body.get("confirm"))
    if op == "blacklist":
        if not confirm:
            return {"error": "confirm required"}
        with open(BLACKLIST_FILE, "w") as f:
            # install-lines, not just blacklist-lines: a boot-time loader
            # on the station bench modprobes nvidia EXPLICITLY, which ignores
            # plain blacklist entries (observed 2026-11-28: driver loaded
            # 13 s after boot despite the blacklist — and a loaded driver
            # + dead card hangs the kernel's device_shutdown on warm
            # reboot). /bin/false blocks explicit loads too; the Load
            # button below bypasses the wall via --ignore-install.
            f.write("# written by ga100vfi console\n"
                    "blacklist nvidia\nblacklist nvidia_drm\n"
                    "blacklist nvidia_modeset\nblacklist nvidia_uvm\n"
                    "blacklist nouveau\n"
                    "install nvidia /bin/false\n"
                    "install nvidia_drm /bin/false\n"
                    "install nvidia_modeset /bin/false\n"
                    "install nvidia_uvm /bin/false\n"
                    "install nouveau /bin/false\n")
        err = _blacklist_image(True)
        if err:
            return {"error": "The blacklist is saved, but the driver can "
                             f"still load at startup: {err}."}
        return {"ok": True, "note": "Blacklist active. The driver stays off "
                "at every startup until you remove the blacklist. Load still "
                "works. If the driver is loaded now, unload it or restart."}
    if op == "unblacklist":
        try:
            os.remove(BLACKLIST_FILE)
        except FileNotFoundError:
            pass
        err = _blacklist_image(False)
        if err:
            return {"error": "The blacklist is removed, but the driver may "
                             f"still stay off at startup: {err}."}
        return {"ok": True, "note": "Blacklist removed. The driver loads at "
                                    "the next startup."}
    if op in ("load", "unload"):
        if op == "unload" and not confirm:
            return {"error": "confirm required"}
        with glitch_lock:
            busy = GLITCH["running"] or GLITCH.get("window_held")
        if op == "load" and busy:
            return {"error": "a hunt or burn is active — finish it first"}
        if not _flash_busy.acquire(blocking=False):
            return {"error": "a flash, backup or overclock job is running — "
                             "wait for it to finish"}
        try:
            out = (_driver_load() if op == "load"
                   else _driver_unload(body.get("stop_desktop") is True))
        finally:
            _flash_busy.release()
        out["state"] = driver_state()
        return out
    return {"error": f"unknown op {op!r}"}


WAKEALARM = "/sys/class/rtc/rtc0/wakealarm"

# Hardware-agnostic cold-cycle verification. We cannot trust the host
# to STAY off: BMC auto-power-recovery, BIOS "wake on PCIe/LAN" and
# similar firmware behaviours power the box back on within seconds,
# silently defeating the cold cycle the fuses need. The console cannot
# rely on a BMC (not every system has one), so it verifies instead:
# the power-off moment is recorded, and on boot the REAL off-duration
# is measured from /proc/uptime. Too-short off => re-arm and power off
# again, up to COLD_MAX_ATTEMPTS times, then report honestly.
COLD_MAX_ATTEMPTS = 3
COLD_SHUTDOWN_MARGIN_S = 8   # poweroff itself takes seconds before S5


def _cold_marker_path():
    return os.path.join(CFG["state_dir"], "cold-reboot.json")


def _cold_last_path():
    return os.path.join(CFG["state_dir"], "cold-reboot-last.json")


def _cold_write(path, obj):
    os.makedirs(CFG["state_dir"], exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(obj, f)
        # hard power-cut follows within seconds (sysrq) — the marker
        # must be on platter, not in the page cache
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
    try:
        dfd = os.open(os.path.dirname(path), os.O_DIRECTORY)
        os.fsync(dfd)
        os.close(dfd)
    except OSError:
        pass


def _arm_wakealarm(off):
    """Arm the RTC wake alarm `off` seconds out; returns the epoch.
    Raises OSError if the kernel refuses or the value does not stick."""
    with open(WAKEALARM, "w") as f:
        f.write("0\n")
    wake = int(time.time()) + off
    with open(WAKEALARM, "w") as f:
        f.write(f"{wake}\n")
    with open(WAKEALARM) as f:
        got = f.read().strip()
    if got != str(wake):
        raise OSError(f"wakealarm readback {got!r} != {wake}")
    return wake


def _sysrq_poweroff():
    """Kernel-level instant power-off (sysrq 'o'). MUST be called within
    ~1 s of arming the wake alarm — any sync/flush work has to happen
    BEFORE arming (HiveOS sreboot ordering), otherwise the alarm fires
    while the OS is still alive and the firmware latches the RTC event,
    powering the box back on seconds after S5."""
    try:
        with open("/proc/sys/kernel/sysrq", "w") as f:
            f.write("1\n")
        with open("/proc/sysrq-trigger", "w") as f:
            f.write("o\n")
        return True
    except OSError:
        return False


def cold_reboot_status_api():
    """GET /api/system/reboot/status — outcome of the last cold cycle."""
    try:
        with open(_cold_last_path()) as f:
            return {"ok": True, **json.load(f)}
    except OSError:
        return {"ok": True, "at": None, "note": "no cold cycle recorded"}


def cold_reboot_verify():
    """Run at console start: did the last power-off actually stay off
    long enough? If not (something firmware-side powers the box back
    on early), re-arm and try again — bounded, then report."""
    try:
        with open(_cold_marker_path()) as f:
            m = json.load(f)
    except (OSError, ValueError):
        return
    try:
        with open("/proc/uptime") as f:
            boot_epoch = time.time() - float(f.read().split()[0])
    except OSError:
        return
    off_actual = boot_epoch - m["armed_epoch"]
    need = m["off_s"]
    att = int(m.get("attempts", 1))
    glog(f"cold-cycle check: host was off ~{off_actual:.0f}s "
         f"(need >= {need}s, attempt {att}/{COLD_MAX_ATTEMPTS})")
    if off_actual >= need + COLD_SHUTDOWN_MARGIN_S:
        _cold_write(_cold_last_path(), {
            "ok": True, "measured_off_s": round(off_actual),
            "attempts": att, "at": int(time.time()),
            "note": f"cold cycle verified: off {off_actual:.0f}s"})
        try:
            os.remove(_cold_marker_path())
        except OSError:
            pass
        return
    if att < COLD_MAX_ATTEMPTS:
        m["attempts"] = att + 1
        m["armed_epoch"] = time.time()
        try:
            subprocess.run(["sync"], timeout=120)
            m["wake_epoch"] = _arm_wakealarm(need)
            _cold_write(_cold_marker_path(), m)
            glog(f"cold cycle came back early ({off_actual:.0f}s) — "
                 f"re-powering off, attempt {m['attempts']}")
            if not _sysrq_poweroff():
                subprocess.Popen(["systemctl", "poweroff"])
            return
        except OSError as e:
            glog(f"cold-cycle retry could not arm alarm: {e}")
    _cold_write(_cold_last_path(), {
        "ok": False, "measured_off_s": round(off_actual), "attempts": att,
        "at": int(time.time()),
        "note": (f"host powers back on after ~{off_actual:.0f}s — firmware "
                 "wake (BIOS wake-on-PCIe/LAN or BMC power-recovery) is "
                 "defeating the cold cycle; disable it in BIOS/BMC")})
    try:
        os.remove(_cold_marker_path())
    except OSError:
        pass


def power_off_doubt():
    """The first unconfirmed burn among the cards in this computer, or None.
    A power-off hits every card, so all of them are asked, not only the
    selected one. A completed cold cycle after that burn clears it: the row
    has already been through a power-off."""
    try:
        cards = fd.find_ga100s()
    except Exception:
        cards = []
    bdfs = [c["bdf"] if isinstance(c, dict) else c for c in cards]
    try:
        with open(_cold_last_path()) as f:
            last = json.load(f)
        cycled = float(last["at"]) if last.get("ok") is True else 0.0
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        cycled = 0.0
    for bdf in bdfs or [None]:
        chip = None
        if bdf:
            try:
                chip = live_chip(bdf)[0]
            except Exception:
                chip = None
        doubt = journal_doubt(_journal_path(), chip=chip)
        if not doubt:
            continue
        try:
            burned_at = datetime.fromisoformat(doubt["ts"]).timestamp()
        except (TypeError, ValueError):
            return doubt
        if burned_at >= cycled:
            return doubt
    return None


def system_reboot_api(body):
    """POST /api/system/reboot cold-cycle the host: full power-off
    (S5) for off_s seconds, then the RTC alarm re-powers it. A warm
    `reboot` never power-cycles the card; a degraded card needs a REAL
    cold cycle (bench rule). Mechanism (owner's pick): write the wake
    epoch to /sys/class/rtc/rtc0/wakealarm, then `systemctl poweroff`
    — no rtcwake dependency (util-linux rtcwake has no -p; -S exists
    but the sysfs path is what we verified on this bench). BIOS must
    allow RTC wake; AC required. On any failure fall back to a warm
    reboot and say so.

    Mock mode NEVER touches the host: this endpoint once rebooted the
    dev laptop mid smoke-test because it lacked the mock guard every
    other destructive endpoint has (2026-11-29)."""
    if CFG["mock"]:
        return {"ok": True, "mode": "mock",
                "note": "reboot skipped in mock mode — host untouched"}
    with glitch_lock:
        running = GLITCH["running"] and (GLITCH.get("params") or {}).get("mode") == "burn"
    if running:
        return {"error": "a burn is running — wait for it to finish, or stop it first",
                "burn_running": True}
    if body.get("ack_half_written") is not True:
        doubt = power_off_doubt()
        if doubt:
            return {"error": "the last burn on this card was never confirmed, so a row may be half-written — the computer was not turned off",
                    "half_written": True, "doubt": doubt}
    off = min(max(int(body.get("off_s", 60)), 5), 3600)
    err = ""
    try:
        # HiveOS sreboot ordering: record intent, arm the alarm LAST,
        # then power off within ~1 s — the window must start at S5, not
        # at the beginning of a long systemd shutdown.
        _cold_write(_cold_marker_path(),
                    {"armed_epoch": time.time(), "off_s": off,
                     "attempts": 1, "wake_epoch": 0})
        # flush EVERYTHING before arming — after the alarm goes in, the
        # only thing allowed to happen is the power-cut (HiveOS sreboot
        # ordering; a sync between arm and S5 steals seconds off the
        # window and can fire the alarm while the OS is still alive)
        subprocess.run(["sync"], timeout=120)
        wake = _arm_wakealarm(off)
        m = json.load(open(_cold_marker_path()))
        m["wake_epoch"] = wake
        _cold_write(_cold_marker_path(), m)
        if _sysrq_poweroff():
            return {"ok": True, "mode": f"poweroff-{off}s-wakealarm-sysrq",
                    "wake_epoch": wake,
                    "note": f"host powers off now, back up in ~{off}s + boot"}
        subprocess.Popen(["systemctl", "poweroff"])
        return {"ok": True, "mode": f"poweroff-{off}s-wakealarm",
                "wake_epoch": wake,
                "note": f"host powers off now, back up in ~{off}s + boot"}
    except OSError as e:
        err = str(e)
    try:
        subprocess.Popen(["systemctl", "reboot"])
        return {"ok": True, "mode": "warm-reboot-fallback",
                "wakealarm_error": err[:200]}
    except OSError as e2:
        return {"error": f"wakealarm: {err}; reboot: {e2}"}


# ---------------------------------------------------------------- vbios flash
# Task 70: the post-DEVID flash phase, living beside the fuse gates. nvflash
# requires the nvidia kernel MODULES UNLOADED (nvidia, nvidia_uvm,
# nvidia_modeset, nvidia_drm) — device-unbound alone is NOT enough (owner,
# 2026-11-27). The Unload nvidia modules action runs the same full unload
# fuse work requires (sysfs unbind + rmmod of the stack).
# The binary is VENDORED in the repo (host/bin/nvflash); mock mode never
# executes it.
VBIOS_FRESH_S = 24 * 3600           # a backup newer than this counts as fresh
VBIOS_PROMPT_ANSWERS = "y\n" * 16   # nvflash prompts; stdin is not interactive
VBIOS_FLASH_TIMEOUT_S = 120
VBIOS_SAVE_TIMEOUT_S = 60
VBIOS_POST_NOTE = ("After a VBIOS flash the card often needs a COLD BOOT "
                   "(PSU off) to attach — missing lspci/nvidia-smi output "
                   "here is NOT proof of failure.")

_nvflash_version_cache: dict = {}


def nvflash_bin():
    """nvflash to use: CFG nvflash_path override -> vendored
    host/bin/nvflash(_linux) -> system PATH nvflash/nvflash_linux
    (HiveOS ships it as nvflash_linux)."""
    if CFG["nvflash_path"]:
        return CFG["nvflash_path"]
    bindir = os.path.join(os.path.dirname(os.path.dirname(
        os.path.dirname(os.path.abspath(__file__)))), "bin")
    for name in ("nvflash", "nvflash_linux"):
        vendored = os.path.join(bindir, name)
        if os.access(vendored, os.X_OK):
            return vendored
    for name in ("nvflash", "nvflash_linux"):
        w = shutil.which(name)
        if w:
            return w
    for name in ("/hive/bin/nvflash_linux", "/hive/bin/nvflash",
                 "/usr/bin/nvflash_linux"):
        if os.access(name, os.X_OK):
            return name
    return None


def md5_of(path):
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def nvflash_info():
    """Path + md5 + version line of the resolved nvflash. Version is cached
    per path and NEVER executed in mock mode. Also never executed while the
    nvidia module is ABSENT: nvflash links NVML, which self-loads nvidia.ko
    via direct syscall — on a degraded card that probe was the boot-panic
    loader (and it hangs 15 s here instead). The version is informational;
    skip the exec, say why."""
    nv = nvflash_bin()
    if not nv:
        return {"found": False, "path": None}
    info = {"found": True, "path": nv}
    if CFG["mock"]:
        info["mock"] = True
        return info
    if not os.path.exists("/sys/module/nvidia"):
        info["version"] = ("not queried — driver not loaded "
                           "(nvflash would auto-load it)")
    elif nv not in _nvflash_version_cache:
        out = sh([nv, "--version"], timeout=15) or ""
        _nvflash_version_cache[nv] = out.splitlines()[0] if out else ""
        info["version"] = _nvflash_version_cache[nv]
    else:
        info["version"] = _nvflash_version_cache[nv]
    try:
        info["md5"] = md5_of(nv)
    except OSError:
        pass
    return info


def vbios_backups_dir():
    return os.path.join(CFG["state_dir"], "vbios-backups")


def rom_dir():
    """ROM picker / listing directory. The configured rom_dir wins when it
    EXISTS (~ expanded); a stale absolute default pointed at a nonexistent
    dir on boxes with other usernames (the /home/user default on
    bench-host, 2026-11-28). Fallback: the home of the user who OWNS the console
    code tree — the service runs as root, but that tree is the human's —
    preferring <home>/nvidia when it exists, else <home>."""
    d = os.path.expanduser(CFG.get("rom_dir") or "")
    if d and os.path.isdir(d):
        return d
    home = os.path.expanduser("~")
    try:
        import pwd
        tree = os.path.dirname(os.path.dirname(
            os.path.dirname(os.path.abspath(__file__))))       # host/
        home = pwd.getpwuid(os.stat(tree).st_uid).pw_dir
    except Exception:
        pass
    cand = os.path.join(home, "nvidia")
    return cand if os.path.isdir(cand) else home


def nvidia_modules_loaded():
    """nvidia kernel modules currently loaded on this host. nvflash needs
    ALL of them OUT — device-unbound alone is not enough (owner,
    2026-11-27). /sys/module is the same load state /api/driver reports
    via lsmod, without a subprocess per poll. Mock mode reports none
    (the mock card has no host stack); tests monkeypatch this to exercise
    the guard."""
    if CFG["mock"]:
        return []
    return [m for m in MODULES if os.path.exists(f"/sys/module/{m}")]


def _rom_info(path):
    return {"name": os.path.basename(path), "path": path,
            "size": os.path.getsize(path), "md5": md5_of(path)}


def _rom_dir_entries(d):
    """*.rom files in d with size+md5, name-sorted; unreadable files skipped."""
    roms = []
    try:
        names = sorted(os.listdir(d))
    except OSError:
        return roms
    for n in names:
        p = os.path.join(d, n)
        if n.lower().endswith(".rom") and os.path.isfile(p):
            try:
                roms.append(_rom_info(p))
            except OSError:
                continue
    return roms


def vbios_browse_api(qdir):
    """GET /api/vbios/browse — file-picker listing. Navigation is within the
    whole filesystem; '..' is resolved by abspath, never by string splice."""
    d = os.path.abspath(os.path.expanduser(qdir or rom_dir()))
    if not os.path.isdir(d):
        return {"error": f"{d} is not a directory"}
    dirs = []
    try:
        for n in sorted(os.listdir(d)):
            if not n.startswith(".") and os.path.isdir(os.path.join(d, n)):
                dirs.append(n)
    except OSError as e:
        return {"error": f"{d}: {e}"}
    parent = os.path.dirname(d)
    return {"dir": d, "parent": parent if parent != d else None,
            "dirs": dirs, "roms": _rom_dir_entries(d)}


def vbios_list_api(bdf=None):
    """GET /api/vbios/list — ROMs in the configured dir, saved backups
    (newest first), driver state summary, nvflash resolution. bdf = the
    GPU the VBIOS card targets (per-card bound driver)."""
    if CFG["mock"]:
        drv = {"bdf": bdf or CFG["bdf"], "bound": None,
               "loaded": nvidia_modules_loaded(), "mock": True}
    else:
        st = driver_state()
        drv = {k: st[k] for k in ("bdf", "bound", "loaded")}
        if bdf:
            drv["bdf"] = bdf
            drv["bound"] = driver_of(bdf)
    backups = []
    bd = vbios_backups_dir()
    try:
        for n in sorted(os.listdir(bd), reverse=True):
            p = os.path.join(bd, n)
            if n.endswith(".rom") and os.path.isfile(p):
                try:
                    backups.append({"name": n, "md5": md5_of(p),
                                    "when": datetime.fromtimestamp(
                                        os.path.getmtime(p)
                                    ).isoformat(timespec="seconds")})
                except OSError:
                    continue
    except OSError:
        pass
    rd = rom_dir()
    return {"rom_dir": rd,
            "roms": _rom_dir_entries(rd),
            "backups": backups, "driver": drv, "nvflash": nvflash_info(),
            "campaign_running": bool(GLITCH["running"])}


# Live view of the running flash tool, read by GET /api/flash/status. It only
# watches: nothing here may ever interrupt or fail a flash.
FLASH: dict = {"running": False, "op": None, "phases": [], "text": "",
               "started": None, "finished": None, "ok": None, "error": None}
_flash_lock = threading.Lock()
_flash_busy = threading.Lock()      # one flash-tool job at a time
_FLASH_MARKS = (("Reading EEPROM", "read"), ("Reading adapter", "read"),
                ("Clearing original firmware", "clear"), ("Erasing", "clear"),
                ("Storing updated firmware", "write"),
                ("Programming", "write"), ("Verifying", "verify"),
                ("Update successful", "written"),
                ("update successful", "written"))


def _flash_phase(name):
    with _flash_lock:
        if FLASH["running"] and (not FLASH["phases"]
                                 or FLASH["phases"][-1]["name"] != name):
            FLASH["phases"].append({"name": name, "t": time.time()})


def _flash_feed(argv, chunk, new):
    try:
        if new:
            step = ("backup" if {"--save", "--saveinfo"} & set(argv) else
                    "test" if "--dry-run" in argv else
                    "ecc" if "--enable-ecc" in argv else
                    "inforom" if "--flashinforom" in argv else "start")
            _flash_phase(step)
        if not chunk:
            return
        with _flash_lock:
            FLASH["text"] = (FLASH["text"] + chunk)[-20000:]
        at, name = max((chunk.rfind(m), n) for m, n in _FLASH_MARKS)
        if at >= 0 and not {"--save", "--saveinfo"} & set(argv):
            _flash_phase(name)
    except Exception:
        pass


def _flash_job(op):
    """Mark an API call as a flash-tool job: visible live, one at a time."""
    def wrap(fn):
        @functools.wraps(fn)
        def run(body=None):
            if not _flash_busy.acquire(blocking=False):
                return {"error": "another flash or backup is still running — "
                                 "wait for it to finish"}
            out = None
            try:
                with _flash_lock:
                    FLASH.update({"running": True, "op": op, "phases": [],
                                  "text": "", "started": time.time(),
                                  "finished": None, "ok": None,
                                  "error": None})
                out = fn(body if body is not None else {})
                return out
            finally:
                with _flash_lock:
                    d = out if isinstance(out, dict) else {}
                    FLASH.update({"running": False, "finished": time.time(),
                                  "ok": bool(d.get("ok")),
                                  "error": d.get("error") or
                                  (None if d else "stopped unexpectedly")})
                _flash_busy.release()
        return run
    return wrap


def _pci_ids(bdf):
    """What the card reported at power-on: a new VBIOS shows its own
    subsystem id only after a cold restart."""
    out = {}
    for k in ("device", "subsystem_device"):
        try:
            with open(f"/sys/bus/pci/devices/{bdf}/{k}") as f:
                out[k] = f.read().strip().lower()
        except OSError:
            out[k] = None
    return out


CMP_SUBSYSTEM = "0x1585"


def old_vbios_running(bdf):
    ids = _pci_ids(bdf)
    return (ids["device"] == "0x20b5"
            and ids["subsystem_device"] == CMP_SUBSYSTEM)


def _boot_epoch():
    with open("/proc/uptime") as f:
        return time.time() - float(f.read().split()[0])


def inforom_restart_due(bdf):
    """True while an InfoROM write is newer than the last start of this
    computer. Any restart counts, a cold one is not needed."""
    try:
        serial = card_serial(bdf)[0]
        last = None
        with open(_journal_path(), "rb") as f:
            for raw in f:
                if b'"inforom_' not in raw:
                    continue
                try:
                    ev = json.loads(raw)
                except ValueError:
                    continue
                if (ev.get("event") in ("inforom_ecc", "inforom_flash",
                                        "inforom_ecc_reset")
                        and ev.get("step") in ("apply", "flash", "reset",
                                               "id-patch-flash")
                        and serial and ev.get("serial") == serial):
                    last = ev.get("ts")
        return bool(last and datetime.fromisoformat(last).timestamp()
                    > _boot_epoch())
    except Exception:
        return False


def flash_status_api():
    now = time.time()
    with _flash_lock:
        f = {**FLASH, "phases": [dict(p) for p in FLASH["phases"]]}
    end = f["finished"] or now
    ph = f["phases"]
    phases = [{"name": p["name"],
               "s": round((ph[i + 1]["t"] if i + 1 < len(ph) else end)
                          - p["t"], 1)} for i, p in enumerate(ph)]
    # a carriage return redraws the line, as on a terminal
    lines = [ln.rstrip("\r").rsplit("\r", 1)[-1].rstrip()
             for ln in f["text"].split("\n")]
    lines = [ln for ln in lines if ln][-12:]
    pct = None
    if f["running"] and lines:
        m = re.findall(r"(\d{1,3})(?:\.\d+)?\s*%", lines[-1])
        if m and int(m[-1]) <= 100:
            pct = int(m[-1])
    if CFG["mock"]:         # the demo has no card to restart
        done = f["op"] == "vbios" and f["ok"] or f["op"] in ("ecc", "test")
        card = {"device": "0x20b5",
                "subsystem_device": "0x1533" if done else CMP_SUBSYSTEM}
    else:
        bdf = effective_bdf(fd.find_ga100s())
        card = {**_pci_ids(bdf), "restart_due": inforom_restart_due(bdf)} if bdf else {}
    return {"running": f["running"], "op": f["op"], "phases": phases,
            "lines": lines, "percent": pct, "ok": f["ok"],
            "error": f["error"], "card": card,
            "elapsed_s": round(end - f["started"], 1) if f["started"] else None}


def _nvflash_run(argv, timeout):
    """nvflash with an explicit argv list (no shell); prompts answered 'y'
    on stdin. Output is read as it is printed. Returns (combined_output,
    returncode); rc -1 on timeout/exec failure with the partial output in
    the text."""
    _flash_feed(argv, "", True)
    try:
        p = subprocess.Popen(argv, shell=False, stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    except OSError as e:
        return f"<<{argv}: {e}>>", -1
    try:
        p.stdin.write(VBIOS_PROMPT_ANSWERS.encode())
        p.stdin.close()
    except OSError:
        pass                        # it ended without reading its input
    fd, got, deadline = p.stdout.fileno(), [], time.monotonic() + timeout
    dec = codecs.getincrementaldecoder("utf-8")("replace")
    timed_out = False
    while True:
        left = deadline - time.monotonic()
        if left <= 0:
            timed_out = True
            p.kill()
            break
        if not select.select([fd], [], [], min(left, 1.0))[0]:
            continue
        chunk = os.read(fd, 65536)
        if not chunk:
            break
        text = dec.decode(chunk)
        got.append(text)
        _flash_feed(argv, text, False)
    out = "".join(got)
    if not timed_out:
        try:
            p.wait(timeout=max(1.0, deadline - time.monotonic()))
        except subprocess.TimeoutExpired:
            timed_out = True
            p.kill()
    p.stdout.close()
    p.wait()
    if timed_out:
        return f"<<TIMEOUT after {timeout}s — partial output:\n{out}>>", -1
    return out.strip(), p.returncode


def _backup_sane(path):
    """None when the saved ROM looks real (non-empty, not all-00, not
    all-FF); the refusal reason otherwise."""
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError as e:
        return f"backup unreadable: {e}"
    if not data:
        return "backup is empty (0 bytes)"
    if set(data) == {0}:
        return "backup is all-00 — not a VBIOS image"
    if set(data) == {0xFF}:
        return "backup is all-FF — not a VBIOS image"
    return None


def _nvflash_dev_args(bdf):
    """nvflash device selection (owner, 2026-11-28: the VBIOS section must
    target the SELECTED GPU, not 'the first adapter'). 5.867 syntax:
    --pcisegbus=<seg>:<bus>:<dev>.<func> — exactly our bdf format."""
    return [f"--pcisegbus={bdf}"] if bdf else []


# nvflash 5.867 command model (verified against host/bin/nvflash --help):
# the legacy -4/-5 flags DO NOT EXIST in this build — passing them makes
# nvflash print 'Command format not recognized' and drop into interactive
# mode (the 2026-11-28 flash abort on bench-host). Modern equivalents:
#   --auto            execute without user intervention (was -4)
#   --overridesub     allow PCI subsystem ID mismatch (was -5) — REQUIRED
#                     on a rebranded card (fused DEVID != ROM subsystem)
#   --nopowerchk      skip power-connector check (CMP wiring vs A100 ROM)
#   --allowdowngrade  permit sidegrade/downgrade ROM versions (retry-safe)
VBIOS_AUTO_OPTS = ["--auto", "--overridesub", "--nopowerchk",
                   "--allowdowngrade"]


def vbios_backup_run(bdf, journal, dest_dir=None, filename=None):
    """nvflash --save into <state_dir>/vbios-backups/<serial>-<stamp>.rom,
    or into dest_dir/filename when the operator picked a save location in
    the Save dialog (owner, 2026-11-28: the button must ASK where to
    save). The vbios_backup journal event is fsync'd BEFORE the command
    runs (same discipline as fuse writes). Returns (rom_info, None) or
    (None, reason)."""
    serial, _src = card_serial(bdf)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    if dest_dir:
        d = os.path.abspath(os.path.expanduser(dest_dir))
        path = os.path.join(d, filename or f"{serial or 'noserial'}-{stamp}.rom")
    else:
        os.makedirs(vbios_backups_dir(), exist_ok=True)
        path = os.path.join(vbios_backups_dir(),
                            f"{serial or 'noserial'}-{stamp}.rom")
    os.makedirs(os.path.dirname(journal) or ".", exist_ok=True)
    journal_append(journal, "vbios_backup", dest=path,
                   **journal_card_fields(bdf))
    if CFG["mock"]:
        with open(path, "wb") as f:          # canned image, no subprocess
            f.write(b"\x55\xaa" * 512)
    else:
        nv = nvflash_bin()
        if not nv:
            return None, ("nvflash not found — vendored host/bin/nvflash "
                          "missing and no nvflash_path/PATH entry")
        out, rc = _nvflash_run([nv, *_nvflash_dev_args(bdf),
                                "--save", path], VBIOS_SAVE_TIMEOUT_S)
        if rc != 0 or not os.path.exists(path):
            tail = "\n".join(out.splitlines()[-15:])
            return None, f"nvflash --save failed (rc {rc}):\n{tail}"
    bad = _backup_sane(path)
    if bad:
        return None, f"backup verification failed: {bad}"
    return _rom_info(path), None


def _fresh_backup(serial):
    """Newest backup of this serial younger than VBIOS_FRESH_S, or None."""
    bd = vbios_backups_dir()
    prefix = f"{serial or 'noserial'}-"
    best, best_mtime = None, 0.0
    try:
        for n in os.listdir(bd):
            if not (n.startswith(prefix) and n.endswith(".rom")):
                continue
            p = os.path.join(bd, n)
            mtime = os.path.getmtime(p)
            if time.time() - mtime < VBIOS_FRESH_S and mtime > best_mtime:
                best, best_mtime = p, mtime
    except OSError:
        return None
    try:
        return _rom_info(best) if best else None
    except OSError:
        return None


@_flash_job("backup")
def vbios_backup_api(body=None):
    """POST /api/vbios/backup — manual 'Save current VBIOS'. Optional
    {dir, filename} from the Save dialog: dir must exist, filename must
    be a plain *.rom name; without them the backup goes to the internal
    backups dir (the flash's fresh-backup logic only trusts that dir)."""
    body = body or {}
    bdf, err = resolve_target(body.get("bdf"))
    if bdf is None:
        return {"error": err}
    dest_dir, filename = body.get("dir"), body.get("filename")
    if dest_dir:
        d = os.path.abspath(os.path.expanduser(str(dest_dir)))
        if not os.path.isdir(d):
            return {"ok": False, "error": f"{d} is not a directory"}
        dest_dir = d
    if filename:
        filename = str(filename).strip()
        if (filename != os.path.basename(filename)
                or not filename.endswith(".rom")
                or filename.startswith(".")):
            return {"ok": False,
                    "error": "filename must be a plain name ending in .rom"}
    entry, bad = vbios_backup_run(bdf, _journal_path(),
                                  dest_dir=dest_dir, filename=filename)
    if bad:
        return {"ok": False, "error": f"backup failed: {bad}"}
    return {"ok": True, "path": entry["path"], "md5": entry["md5"]}


def vb_post_verify(bdf):
    """Best-effort 'did the card come back' after a flash. nvidia-smi is
    skipped while the module is absent (NVML would auto-load the driver)."""
    if CFG["mock"]:
        return {"lspci": "03:00.0 0302: 10de:20b5 (rev a1)",
                "nvidia_smi": "name, memory.total [MiB]\n"
                              "NVIDIA A100 80GB HBM2, 81920 MiB",
                "note": VBIOS_POST_NOTE, "mock": True}
    slot = bdf.split(":", 1)[1] if bdf.count(":") == 2 else bdf
    lspci = sh(["lspci", "-n", "-s", slot], timeout=15)
    if os.path.exists("/sys/module/nvidia"):
        smi = sh(["nvidia-smi", "--query-gpu=name,memory.total",
                  "--format=csv"], timeout=15)
    else:
        smi = ("nvidia-smi skipped — driver not loaded "
               "(NVML would auto-load it)")
    return {"lspci": lspci, "nvidia_smi": smi, "note": VBIOS_POST_NOTE}


@_flash_job("vbios")
def vbios_flash_api(body):
    """POST /api/vbios/flash — the end-to-end flash phase: fresh backup
    (refusing the flash if save/verify fails), optional --protectoff, then
    `nvflash -4 -5 <rom>`. Guards: confirm, rom exists, no campaign running,
    NO nvidia kernel module loaded (nvflash needs the modules out, not
    merely the device unbound — owner, 2026-11-27) and no driver bound.
    Mock mode: canned outputs, no subprocess."""
    if not body.get("confirm"):
        return {"error": "confirm required — flashing rewrites the SPI VBIOS "
                         "(irreversible-ish; board-id mismatch from nvflash "
                         "is expected on a rebranded card)"}
    rom = body.get("rom") or ""
    if not rom.lower().endswith(".rom") or not os.path.isfile(rom):
        return {"error": f"rom {rom!r} is not an existing *.rom file"}
    if GLITCH["running"]:
        return {"error": "glitch campaign running — the card must be idle "
                         "for a flash"}
    bdf, err = resolve_target(body.get("bdf"))
    if bdf is None:
        return {"error": err}
    loaded = nvidia_modules_loaded()
    if loaded:
        return {"error": "nvidia kernel modules loaded: " + ", ".join(loaded) +
                         " — nvflash requires them UNLOADED (unbinding the "
                         "device is not enough); use 'Unload nvidia modules' "
                         "on this card"}
    bound = driver_of(bdf)
    if bound:
        return {"error": f"driver '{bound}' is bound to {bdf} — unload it "
                         "from the device before flashing (Unload nvidia "
                         "modules button / Drivers tab)"}
    if not CFG["mock"] and not nvflash_bin():
        return {"error": "nvflash not found — vendored host/bin/nvflash "
                         "missing and no nvflash_path/PATH entry"}
    journal = _journal_path()
    serial, _src = card_serial(bdf)
    backup = _fresh_backup(serial)
    if backup is None:
        fresh, bad = vbios_backup_run(bdf, journal)
        if bad:
            return {"ok": False, "error": f"refusing flash — backup failed: {bad}"}
        backup = fresh
    protectoff = bool(body.get("protectoff"))
    if protectoff:
        journal_append(journal, "vbios_flash", rom=rom,
                       step="protectoff", **journal_card_fields(bdf))
        if CFG["mock"]:
            out, rc = "mock: protectoff done", 0
        else:
            out, rc = _nvflash_run([nvflash_bin(), *_nvflash_dev_args(bdf),
                                    "--protectoff"], VBIOS_SAVE_TIMEOUT_S)
        if rc != 0:
            return {"ok": False, "error": "nvflash --protectoff failed — "
                    "flash NOT attempted", "output_tail": out,
                    "backup": {"path": backup["path"], "md5": backup["md5"]}}
    journal_append(journal, "vbios_flash", rom=rom, step="flash",
               **journal_card_fields(bdf))
    if CFG["mock"]:
        out, rc = "mock: flash complete", 0
    else:
        out, rc = _nvflash_run([nvflash_bin(), *_nvflash_dev_args(bdf),
                                *VBIOS_AUTO_OPTS, rom],
                               VBIOS_FLASH_TIMEOUT_S)
    return {"ok": rc == 0, "output_tail": out,
            "protectoff": protectoff,
            "backup": {"path": backup["path"], "md5": backup["md5"]},
            "post_verify": vb_post_verify(bdf)}


# ---------------------------------------------------------------- InfoROM flash
# nvflash InfoROM ops (--saveinfo / --flashinforom). Proven procedure:
# A100 ECC provisioning round-trips (2026-11-18/19, byte-identical
# readbacks). InfoROM writes are near-irreversible — the gates here are
# mandatory, not advisory:
#   * same driver/module guards as the VBIOS flash (nvflash needs the
#     nvidia MODULES out, device-unbound alone is not enough);
#   * DEVICE-ID GATE: the ROM-object device id (u16 LE @ flat offset 136
#     of the .ifr) must match the card's PCI device id. A rebranded card
#     (e.g. A100 0x20B5 carrying a CMP 0x20C2 InfoROM) is REFUSED unless
#     patch_ids is set — then the proven 2-byte identity patch is applied
#     to a COPY: byte 136 -> card device-id low byte, u16 LE @140 -> the
#     card's real subsystem_device from sysfs. Byte 140 is NOT a
#     checksum — delta arithmetic there FAILS on other cards (pitfall,
#     2026-11-19); always write the actual subsystem_device.
#   * flash: nvflash --pcisegbus=<bdf> --auto --noconfirm --flashinforom F
#   * verify: --saveinfo readback must be BYTE-IDENTICAL to the flashed
#     file; the readback is the only truth, the nvflash banner is not.
INFOROM_FLASH_TIMEOUT_S = 180
INFOROM_DEVID_OFF = 136
INFOROM_SUBSYS_OFF = 140


def inforom_backups_dir():
    return os.path.join(CFG["state_dir"], "inforom-backups")


def _ifr_info(path):
    return {"name": os.path.basename(path), "path": path,
            "size": os.path.getsize(path), "md5": md5_of(path)}


def _ifr_dir_entries(d):
    """*.ifr files in d with size+md5, name-sorted; unreadable skipped."""
    out = []
    try:
        names = sorted(os.listdir(d))
    except OSError:
        return out
    for n in names:
        p = os.path.join(d, n)
        if n.lower().endswith(".ifr") and os.path.isfile(p):
            try:
                out.append(_ifr_info(p))
            except OSError:
                continue
    return out


def inforom_browse_api(qdir):
    """GET /api/inforom/browse — *.ifr file picker (same navigation rules
    as the VBIOS picker: abspath '..', never string splice)."""
    d = os.path.abspath(os.path.expanduser(qdir or rom_dir()))
    if not os.path.isdir(d):
        return {"error": f"{d} is not a directory"}
    dirs = []
    try:
        for n in sorted(os.listdir(d)):
            if not n.startswith(".") and os.path.isdir(os.path.join(d, n)):
                dirs.append(n)
    except OSError as e:
        return {"error": f"{d}: {e}"}
    parent = os.path.dirname(d)
    return {"dir": d, "parent": parent if parent != d else None,
            "dirs": dirs, "ifrs": _ifr_dir_entries(d)}


def _card_ids(bdf):
    """(device_id, subsystem_device) of the card as ints, from lspci -n
    and sysfs; None entries when unreadable."""
    dev = sub = None
    out = sh(["lspci", "-n", "-s", bdf], timeout=15) if bdf else ""
    for tok in (out or "").replace("\n", " ").split():
        if tok.startswith("10de:"):
            try:
                dev = int(tok.split(":")[1], 16)
            except ValueError:
                pass
            break
    try:
        with open(f"/sys/bus/pci/devices/{bdf}/subsystem_device") as f:
            sub = int(f.read().strip(), 16)
    except (OSError, ValueError):
        pass
    return dev, sub


def _ifr_ids(path):
    """(rom_devid, rom_subsys) u16 LE at the flat IFR offsets; None when
    the file is too short/unreadable."""
    try:
        with open(path, "rb") as f:
            data = f.read(INFOROM_SUBSYS_OFF + 2)
    except OSError:
        return None, None
    if len(data) < INFOROM_SUBSYS_OFF + 2:
        return None, None
    return (int.from_bytes(data[INFOROM_DEVID_OFF:INFOROM_DEVID_OFF + 2],
                           "little"),
            int.from_bytes(data[INFOROM_SUBSYS_OFF:INFOROM_SUBSYS_OFF + 2],
                           "little"))


def _ifr_patch_ids(path, bdf):
    """Proven identity patch: copy the .ifr, set byte 136 to the card's
    device-id LOW BYTE and the u16 LE @140 to the card's actual
    subsystem_device. Returns (patched_path, None) or (None, reason)."""
    dev, sub = _card_ids(bdf)
    if dev is None or sub is None:
        return None, (f"cannot read card identity at {bdf} "
                      f"(device={dev and hex(dev)}, "
                      f"subsystem={sub and hex(sub)}) — refusing to patch")
    try:
        with open(path, "rb") as f:
            data = bytearray(f.read())
    except OSError as e:
        return None, f"cannot read {path}: {e}"
    if len(data) < INFOROM_SUBSYS_OFF + 2:
        return None, f"{path} too small to be an InfoROM image"
    data[INFOROM_DEVID_OFF] = dev & 0xFF
    data[INFOROM_SUBSYS_OFF:INFOROM_SUBSYS_OFF + 2] = sub.to_bytes(2, "little")
    dst = os.path.join(os.path.dirname(path),
                       os.path.splitext(os.path.basename(path))[0]
                       + f"-{bdf.replace(':', '')}-patched.ifr")
    try:
        with open(dst, "wb") as f:
            f.write(data)
    except OSError as e:
        return None, f"cannot write {dst}: {e}"
    return dst, None


def inforom_list_api(bdf=None):
    """GET /api/inforom/list — *.ifr in the rom dir, saved InfoROM
    backups (newest first), driver state, nvflash, and the card/file
    device-id pair the flash gate will use."""
    if CFG["mock"]:
        drv = {"bdf": bdf or CFG["bdf"], "bound": None,
               "loaded": nvidia_modules_loaded(), "mock": True}
        card = {"device": "0x20b5", "subsystem": "0x1533"}
    else:
        st = driver_state()
        drv = {k: st[k] for k in ("bdf", "bound", "loaded")}
        if bdf:
            drv["bdf"] = bdf
            drv["bound"] = driver_of(bdf)
        dev, sub = _card_ids(bdf or CFG["bdf"])
        card = {"device": dev and hex(dev), "subsystem": sub and hex(sub)}
    backups = []
    bd = inforom_backups_dir()
    try:
        for n in sorted(os.listdir(bd), reverse=True):
            p = os.path.join(bd, n)
            if n.endswith(".ifr") and os.path.isfile(p):
                try:
                    backups.append({"name": n, "md5": md5_of(p),
                                    "when": datetime.fromtimestamp(
                                        os.path.getmtime(p)
                                    ).isoformat(timespec="seconds")})
                except OSError:
                    continue
    except OSError:
        pass
    rd = rom_dir()
    return {"rom_dir": rd, "ifrs": _ifr_dir_entries(rd),
            "backups": backups, "driver": drv, "nvflash": nvflash_info(),
            "card": card, "campaign_running": bool(GLITCH["running"])}


def _nvflash_save_ifr(nv, bdf, path):
    """Save the InfoROM to <path> (*.ifr). nvflash builds disagree on the
    flag: older ones have --saveinfo; the vendored 5.867 has no --saveinfo
    at all and saves the InfoROM via --save when the target ends in .ifr
    (proven 2026-11-30: --saveinfo -> 'Command format not recognized',
    --save x.ifr -> 'Primary InfoROM (IR) Configuration Data saved').
    Try --saveinfo first, fall back to --save; return (out, rc) of the
    attempt that produced a file."""
    out, rc = _nvflash_run([nv, *_nvflash_dev_args(bdf),
                            "--saveinfo", path], VBIOS_SAVE_TIMEOUT_S)
    if rc == 0 and os.path.exists(path):
        return out, rc
    out2, rc2 = _nvflash_run([nv, *_nvflash_dev_args(bdf),
                              "--save", path], VBIOS_SAVE_TIMEOUT_S)
    return (out2, rc2) if (rc2 == 0 or os.path.exists(path)) else (out, rc)


def inforom_backup_run(bdf, journal, dest_dir=None, filename=None):
    """nvflash --saveinfo into <state_dir>/inforom-backups/<serial>-<stamp>
    .ifr (or dest_dir/filename). Journal fsync'd BEFORE the command.
    Sanity: non-empty, not all-00/FF. Returns (ifr_info, None)|(None, why)."""
    serial, _src = card_serial(bdf)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    if dest_dir:
        d = os.path.abspath(os.path.expanduser(dest_dir))
        path = os.path.join(d, filename or f"{serial or 'noserial'}-{stamp}.ifr")
    else:
        os.makedirs(inforom_backups_dir(), exist_ok=True)
        path = os.path.join(inforom_backups_dir(),
                            f"{serial or 'noserial'}-{stamp}.ifr")
    os.makedirs(os.path.dirname(journal) or ".", exist_ok=True)
    journal_append(journal, "inforom_backup", dest=path,
                   **journal_card_fields(bdf))
    if CFG["mock"]:
        blob = bytearray(b"\x00" * 1024)
        blob[INFOROM_DEVID_OFF:INFOROM_DEVID_OFF + 2] = (0x20B5).to_bytes(2, "little")
        blob[INFOROM_SUBSYS_OFF:INFOROM_SUBSYS_OFF + 2] = (0x1533).to_bytes(2, "little")
        with open(path, "wb") as f:
            f.write(blob)
    else:
        nv = nvflash_bin()
        if not nv:
            return None, ("nvflash not found — vendored host/bin/nvflash "
                          "missing and no nvflash_path/PATH entry")
        out, rc = _nvflash_save_ifr(nv, bdf, path)
        if rc != 0 or not os.path.exists(path):
            tail = "\n".join(out.splitlines()[-15:])
            return None, f"nvflash InfoROM save failed (rc {rc}):\n{tail}"
    bad = _backup_sane(path)
    if bad:
        return None, f"backup verification failed: {bad.replace('VBIOS', 'InfoROM')}"
    return _ifr_info(path), None


@_flash_job("backup")
def inforom_backup_api(body=None):
    """POST /api/inforom/backup — manual 'Save current InfoROM'. Optional
    {dir, filename} (plain *.ifr name); default goes to the internal
    backups dir."""
    body = body or {}
    bdf, err = resolve_target(body.get("bdf"))
    if bdf is None:
        return {"error": err}
    dest_dir, filename = body.get("dir"), body.get("filename")
    if dest_dir:
        d = os.path.abspath(os.path.expanduser(str(dest_dir)))
        if not os.path.isdir(d):
            return {"ok": False, "error": f"{d} is not a directory"}
        dest_dir = d
    if filename:
        filename = str(filename).strip()
        if (filename != os.path.basename(filename)
                or not filename.endswith(".ifr")
                or filename.startswith(".")):
            return {"ok": False,
                    "error": "filename must be a plain name ending in .ifr"}
    entry, bad = inforom_backup_run(bdf, _journal_path(),
                                    dest_dir=dest_dir, filename=filename)
    if bad:
        return {"ok": False, "error": f"backup failed: {bad}"}
    return {"ok": True, "path": entry["path"], "md5": entry["md5"]}


def _patch_inforom_script():
    """Locate gpu-unlock's patch_inforom.py: explicit CFG path wins, then
    the VENDORED copy shipped with the console (host/tools/
    patch_inforom.py — upstream 3.0.0-beta + 0x20B5 added to
    SUPPORTED_DEVICES line 34, Zagitta's required A100 modification),
    then a sibling gpu-unlock checkout (bench-host layout: ~/nvidia/gpu-unlock/
    tools/), then <rom_dir>/gpu-unlock/tools. Returns the path or None."""
    cands = []
    if CFG.get("patch_inforom_path"):
        cands.append(os.path.expanduser(CFG["patch_inforom_path"]))
    here = os.path.dirname(os.path.dirname(
        os.path.dirname(os.path.abspath(__file__))))              # host/
    cands.append(os.path.join(here, "tools", "patch_inforom.py"))
    try:
        import pwd
        tree = here
        home = pwd.getpwuid(os.stat(tree).st_uid).pw_dir
    except Exception:
        home = os.path.expanduser("~")
    cands += [os.path.join(home, "nvidia", "gpu-unlock", "tools",
                           "patch_inforom.py"),
              os.path.join(home, "gpu-unlock", "tools", "patch_inforom.py"),
              os.path.join(rom_dir(), "gpu-unlock", "tools",
                           "patch_inforom.py")]
    for c in cands:
        if os.path.isfile(c):
            return c
    return None


def _ecc_id_patch_recovery(out, bdf, journal):
    """Recovery for the nvflash InfoROM device-id gate on the ECC path.

    patch_inforom.py deliberately runs nvflash without overrides, so a
    card whose InfoROM declares a different device-id than the adapter
    (normal after a VBIOS rebrand: the PCI id comes from the VBIOS, the
    InfoROM keeps its factory id) fails verification with 'exit 17,
    differing objects'. The gate itself is logged only in the run dir's
    nvflash.log. Recovery mirrors /api/inforom/flash's proven gate
    logic: take the script's staged patched.ifr, align its ROM-object
    identity fields to the card's CURRENT ids in a COPY
    (_ifr_patch_ids), flash that, and verify by readback md5.
    Returns (info, None) on a completed attempt, (None, reason) on a
    setup failure, (None, None) when the failure was NOT the id gate
    (caller keeps the original error)."""
    m = re.search(r"Backup and NVFlash log: (\S+)", out or "")
    if not m:
        return None, "could not locate the staged run directory"
    d = m.group(1)
    try:
        with open(os.path.join(d, "nvflash.log"),
                  encoding="utf-8", errors="replace") as f:
            logtxt = f.read()
    except OSError:
        logtxt = ""
    if "ID mismatch" not in logtxt:
        return None, None
    cand = os.path.join(d, "patched.ifr")
    if not os.path.isfile(cand):
        return None, f"staged patched.ifr missing in {d}"
    copy, bad = _ifr_patch_ids(cand, bdf)
    if bad:
        return None, f"id patch failed: {bad}"
    nv = nvflash_bin()
    journal_append(journal, "inforom_ecc", step="id-patch-flash",
                   file=copy, **journal_card_fields(bdf))
    out2, rc2 = _nvflash_run([nv, *_nvflash_dev_args(bdf), "--auto",
                              "--noconfirm", "--flashinforom", copy],
                             INFOROM_FLASH_TIMEOUT_S)
    serial, _s = card_serial(bdf)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    vpath = os.path.join(inforom_backups_dir(),
                         f"{serial or 'noserial'}-{stamp}-ecc-verify.ifr")
    out3, rc3 = _nvflash_save_ifr(nv, bdf, vpath)
    identical = (rc3 == 0 and os.path.exists(vpath)
                 and md5_of(vpath) == md5_of(copy))
    journal_append(journal, "inforom_ecc", step="id-patch-verify",
                   ok=identical, readback=vpath, **journal_card_fields(bdf))
    note = ("nvflash's device-id gate refused the raw image (InfoROM "
            "declares a different id than the adapter — normal after a "
            "VBIOS rebrand). Flashed the identity-patched copy instead; "
            + ("readback MATCHES — EEN/ECC are in the InfoROM."
               if identical else
               "readback DOES NOT MATCH — do not retry blindly; inspect "
               + vpath)
            + " ECC activates at the next restart.")
    return {"rc": rc2, "identical": identical, "copy": copy, "verify": vpath,
            "note": note,
            "output": (out2 or "") + "\n--- readback ---\n" + (out3 or
                       "") + "\nflashed copy: " + str(copy) +
                       "\nverify image: " + vpath}, None


@_flash_job("ecc")
def inforom_ecc_api(body):
    """POST /api/inforom/ecc — gpu-unlock patch_inforom.py apply
    --enable-ecc (Zagitta's ECC provisioning flow). ALWAYS runs --dry-run
    first (backup + patch, no write) and refuses to proceed if that
    fails; then the real apply unless dry_run was requested. Guards:
    confirm (apply only), modules unloaded + driver unbound (the script
    itself demands it), script + nvflash present. Backups go to the
    console's inforom-backups dir (persistent storage). If the write is
    refused by nvflash's device-id gate (InfoROM id != adapter id, e.g.
    after a VBIOS rebrand), the console automatically retries through
    _ecc_id_patch_recovery: identity-patched copy of the staged image,
    flashed and readback-verified (disable with no_id_patch). ECC
    actually takes effect at the next restart; verify afterwards with
    nvidia-smi -q -d ECC (ecc.mode.current/pending = Enabled)."""
    body = body or {}
    dry = bool(body.get("dry_run"))
    if not dry and not body.get("confirm"):
        return {"error": "confirm required — --enable-ecc writes the "
                         "InfoROM EEN object (near-irreversible; ECC "
                         "activates at the next cold boot)"}
    bdf, err = resolve_target(body.get("bdf"))
    if bdf is None:
        return {"error": err}
    loaded = nvidia_modules_loaded()
    if loaded:
        return {"error": "nvidia kernel modules loaded: " + ", ".join(loaded) +
                         " — patch_inforom.py requires them UNLOADED "
                         "(reboot into a blacklisted environment or use "
                         "'Unload nvidia modules')"}
    bound = driver_of(bdf)
    if bound:
        return {"error": f"driver '{bound}' is bound to {bdf} — unbind it "
                         "before the ECC write"}
    if not CFG["mock"] and old_vbios_running(bdf):
        return {"error": "the card is still running its old VBIOS — do a "
                         "cold restart after the VBIOS flash, then patch the "
                         "InfoROM. Nothing was written."}
    script = _patch_inforom_script()
    if not script and not CFG["mock"]:
        return {"error": "patch_inforom.py not found — set "
                         "patch_inforom_path in the console config or put "
                         "the gpu-unlock checkout next to the console tree"}
    nv = nvflash_bin()
    if not nv and not CFG["mock"]:
        return {"error": "nvflash not found — the script needs it "
                         "(--nvflash)"}
    bdir = (body.get("backup_dir") or "").strip() or inforom_backups_dir()
    bdir = os.path.expanduser(bdir)
    try:
        os.makedirs(bdir, exist_ok=True)
    except OSError as e:
        return {"error": f"backup dir unusable: {e}"}
    if not os.access(bdir, os.W_OK):
        return {"error": f"backup dir not writable: {bdir}"}
    journal = _journal_path()
    base = [sys.executable, script or "patch_inforom.py", "apply",
            "--bdf", bdf, "--backup-dir", bdir]
    if nv:
        base += ["--nvflash", nv]
    steps = []
    journal_append(journal, "inforom_ecc", step="dry-run",
                   **journal_card_fields(bdf))
    rc = 0
    if CFG["mock"]:
        steps.append({"step": "dry-run", "output": "mock: dry-run ok",
                      "rc": 0})
    else:
        out, rc = _nvflash_run(base + ["--dry-run"], 300)
        steps.append({"step": "dry-run", "output": out, "rc": rc})
        if rc != 0:
            return {"ok": False, "steps": steps,
                    "error": "dry-run failed — NOTHING written; fix the "
                             "cause (see output) before applying"}
    if dry:
        return {"ok": True, "dry_run": True, "steps": steps,
                "note": "dry-run only — backup + patched image staged in "
                        + bdir + ", card untouched"}
    journal_append(journal, "inforom_ecc", step="apply",
                   **journal_card_fields(bdf))
    note = ("ECC turns on at the next restart of the computer; "
            "verify with nvidia-smi -q -d ECC (ecc.mode.current/pending)")
    if CFG["mock"]:
        steps.append({"step": "apply", "output": "mock: ecc apply ok",
                      "rc": 0})
    else:
        out, rc = _nvflash_run(base + ["--enable-ecc"], 300)
        steps.append({"step": "apply", "output": out, "rc": rc})
        if rc != 0 and "differing objects" in out and not body.get(
                "no_id_patch"):
            info, rerr = _ecc_id_patch_recovery(out, bdf, journal)
            if info:
                steps.append({"step": "id-patch-flash",
                              "output": info["output"], "rc": info["rc"]})
                return {"ok": info["rc"] == 0 and info["identical"],
                        "steps": steps,
                        "note": note + " Recovery: " + info["note"]}
            if rerr:
                steps.append({"step": "id-patch-flash", "output": rerr,
                              "rc": 1})
    return {"ok": rc == 0, "steps": steps,
            "note": note}


@_flash_job("inforom")
def inforom_flash_api(body):
    """POST /api/inforom/flash — guarded InfoROM write:
    confirm + *.ifr exists + no campaign + modules unloaded + driver
    unbound + nvflash present, then the DEVICE-ID GATE (see block
    comment): mismatch refuses unless patch_ids, which writes a patched
    COPY and flashes that instead. After the flash the InfoROM is read
    back with --saveinfo and must be BYTE-IDENTICAL to the flashed file
    — that comparison, not the nvflash exit code, decides ok."""
    if not body.get("confirm"):
        return {"error": "confirm required — an InfoROM write is "
                         "near-irreversible (no second SPI bank)"}
    src = body.get("file") or ""
    if not src.lower().endswith(".ifr") or not os.path.isfile(src):
        return {"error": f"file {src!r} is not an existing *.ifr file"}
    if GLITCH["running"]:
        return {"error": "glitch campaign running — the card must be idle "
                         "for an InfoROM write"}
    bdf, err = resolve_target(body.get("bdf"))
    if bdf is None:
        return {"error": err}
    loaded = nvidia_modules_loaded()
    if loaded:
        return {"error": "nvidia kernel modules loaded: " + ", ".join(loaded) +
                         " — nvflash requires them UNLOADED (unbinding the "
                         "device is not enough); use 'Unload nvidia modules'"}
    bound = driver_of(bdf)
    if bound:
        return {"error": f"driver '{bound}' is bound to {bdf} — unload it "
                         "before an InfoROM write"}
    if not CFG["mock"] and not nvflash_bin():
        return {"error": "nvflash not found — vendored host/bin/nvflash "
                         "missing and no nvflash_path/PATH entry"}
    journal = _journal_path()
    flash_file, note = src, None
    if not CFG["mock"]:
        rom_dev, rom_sub = _ifr_ids(src)
        card_dev, card_sub = _card_ids(bdf)
        if rom_dev is None:
            return {"error": f"cannot read device-id fields of {src} — "
                             "not a flat InfoROM image?"}
        if (card_dev is not None and rom_dev & 0xFFFF) != (card_dev & 0xFFFF):
            if not body.get("patch_ids"):
                return {"error":
                        f"device-id mismatch: image ROM object says "
                        f"{hex(rom_dev)}, card at {bdf} is {hex(card_dev)} "
                        f"(subsystem image {hex(rom_sub)} vs card "
                        f"{hex(card_sub)}) — nvflash would refuse with "
                        f"'ID mismatch'. Tick 'patch ids' to apply the "
                        f"proven 2-byte identity patch to a COPY "
                        f"(byte 136 -> card device low byte, u16 @140 -> "
                        f"card subsystem_device) and flash that"}
            patched, bad = _ifr_patch_ids(src, bdf)
            if bad:
                return {"ok": False, "error": f"id patch failed: {bad}"}
            flash_file = patched
            note = (f"patched copy flashed: {patched} "
                    f"(devid {hex(rom_dev)}->{hex(card_dev)}, "
                    f"subsys {hex(rom_sub)}->{hex(card_sub)})")
    serial, _src2 = card_serial(bdf)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    pre, bad = inforom_backup_run(bdf, journal)
    if bad:
        return {"ok": False,
                "error": f"refusing flash — InfoROM backup failed: {bad}"}
    journal_append(journal, "inforom_flash", file=flash_file,
                   step="flash", **journal_card_fields(bdf))
    if CFG["mock"]:
        out, rc = "mock: inforom flash complete", 0
    else:
        out, rc = _nvflash_run([nvflash_bin(), *_nvflash_dev_args(bdf),
                                "--auto", "--noconfirm",
                                "--flashinforom", flash_file],
                               INFOROM_FLASH_TIMEOUT_S)
    verify = {"readback": None, "identical": False}
    vpath = os.path.join(inforom_backups_dir(),
                         f"{serial or 'noserial'}-{stamp}-verify.ifr")
    if CFG["mock"]:
        import shutil
        shutil.copyfile(flash_file, vpath)
    else:
        out2, rc2 = _nvflash_save_ifr(nvflash_bin(), bdf, vpath)
        if rc2 != 0 or not os.path.exists(vpath):
            return {"ok": False,
                    "error": "flash command finished but READBACK FAILED "
                             f"(rc {rc2}) — read the card again before any "
                             "further write",
                    "output_tail": out + "\n--- readback ---\n" + out2,
                    "backup": {"path": pre["path"], "md5": pre["md5"]}}
    try:
        verify = {"readback": vpath,
                  "identical": md5_of(vpath) == md5_of(flash_file)}
    except OSError as e:
        verify = {"readback": vpath, "identical": False, "error": str(e)}
    return {"ok": rc == 0 and verify["identical"],
            "output_tail": out, "note": note,
            "flashed_file": flash_file,
            "backup": {"path": pre["path"], "md5": pre["md5"]},
            "verify": verify, "post_verify": vb_post_verify(bdf)}


ECC_COUNT_FIELDS = ("corrected.volatile", "uncorrected.volatile",
                    "corrected.aggregate", "uncorrected.aggregate")


def _ecc_counts(bdf):
    """Read the four ECC error counters via nvidia-smi. None unless every
    value parses as an int (a [N/A] or a failed command means unknown)."""
    fields = ",".join("ecc.errors." + f + ".total" for f in ECC_COUNT_FIELDS)
    try:
        out = sh(["nvidia-smi", "--id=" + bdf, "--query-gpu=" + fields,
                  "--format=csv,noheader,nounits"])
        line = out.splitlines()[0].strip()
        values = [v.strip() for v in line.split(",")]
        if len(values) != len(ECC_COUNT_FIELDS):
            return None
        counts = dict(zip(ECC_COUNT_FIELDS, (int(v) for v in values)))
        return counts
    except Exception:
        return None


def _ecc_reset_images(data):
    """(without, blank, changed): this InfoROM without its ECC records, and
    the same InfoROM with an empty ECC record. nvflash keeps the card's
    counters when it is only given an empty record, so the record has to go
    first. Only the layout the ECC patch makes is accepted: both records at
    the end of the file. Everything else in the InfoROM stays the same."""
    import importlib.util
    path = _patch_inforom_script()
    if path is None:
        raise ValueError("patch_inforom.py not found")
    spec = importlib.util.spec_from_file_location("patch_inforom", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    objects = mod.parse_ifr(data)
    default = mod.DEFAULTS[b"ECC"]
    ecc = objects.get(b"ECC")
    if ecc is None:
        raise ValueError("this InfoROM has no ECC record. Use InfoROM patch "
                         "for ECC to add one")
    if len(ecc) != len(default) or ecc[:8] != default[:8]:
        raise ValueError("the ECC record has an unknown format")
    slots = [(i, data[i:i + 3], struct.unpack_from("<H", data, i + 3)[0])
             for i in mod.DIRECTORY if data[i:i + 5] != bytes(5)]
    tail = slots[-2:]
    cut = min(off for _i, _t, off in tail)
    if ({t for _i, t, _o in tail} != {b"EEN", b"ECC"}
            or len(data) - cut != len(ecc) + len(objects[b"EEN"])
            or any(off >= cut for _i, _t, off in slots[:-2])):
        raise ValueError("the ECC record is not where the ECC patch puts it")
    without = bytearray(data[:cut])
    for i, _t, _o in tail:
        without[i:i + 5] = bytes(5)
    blank = bytearray(data)
    at = next(off for _i, t, off in tail if t == b"ECC")
    blank[at:at + len(default)] = default
    without, blank = bytes(without), bytes(blank)
    left, full = mod.parse_ifr(without), mod.parse_ifr(blank)
    if (set(objects) - set(left) != {b"EEN", b"ECC"}
            or any(left[t] != objects[t] for t in left if t != b"ROM")
            or any(full[t] != objects[t] for t in full if t != b"ECC")):
        raise ValueError("the change would touch more than the ECC record")
    return without, blank, ecc != default


def _has_ecc_record(path):
    """True/False from a saved InfoROM, None when it cannot be read."""
    try:
        with open(path, "rb") as f:
            head = f.read(112)
        if head[:4] != b"ROM\x01":
            return None
        return any(head[i:i + 3] == b"ECC" for i in range(14, 109, 5))
    except (OSError, TypeError):
        return None


DRIVER_HOLD_FILE = "/run/modprobe.d/ga100-inforom-hold.conf"


@contextlib.contextmanager
def _driver_hold():
    """Keep the driver from loading between two InfoROM writes: some systems
    load it again by themselves within seconds. /run is empty after a
    restart, so this can never outlive one."""
    made = False
    try:
        os.makedirs(os.path.dirname(DRIVER_HOLD_FILE), exist_ok=True)
        with open(DRIVER_HOLD_FILE, "w") as f:
            f.write("".join(f"install {m} /bin/false\n" for m in (
                "nvidia", "nvidia_uvm", "nvidia_modeset", "nvidia_drm",
                "nvidia_peermem")))
        made = True
    except OSError:
        pass            # each write still checks that the driver is unloaded
    try:
        yield
    finally:
        if made:
            try:
                os.unlink(DRIVER_HOLD_FILE)
            except OSError:
                pass


def inforom_ecc_reset_api(body):
    """POST /api/inforom/ecc_reset — clear the ECC error counters only; this
    repairs nothing. Two InfoROM writes, each read back: first without the
    ECC record, then with an empty one. The driver cannot clear the lifetime
    counters of these cards, so it has to be unloaded."""
    if GLITCH["running"]:
        return {"error": "glitch campaign running — the card must be idle "
                         "for an ECC counter reset"}
    bdf, err = resolve_target(body.get("bdf"))
    if bdf is None:
        return {"error": err}
    bound = driver_of(bdf)
    if bound == "nvidia":
        now = _ecc_counts(bdf)
        if now is not None and not any(now.values()):
            return {"error": "The ECC error counters of this card are "
                             "already zero."}
        return {"counts": now, "error": "The NVIDIA driver is loaded. " + (
            f"Lifetime errors now: {now['corrected.aggregate']} corrected, "
            f"{now['uncorrected.aggregate']} uncorrected. " if now else "") +
            "To clear them, stop every program that uses the GPU, unload the "
            "driver and press this button again. If the driver comes back by "
            "itself, use Blacklist in the Drivers tab until you are done."}
    if nvidia_modules_loaded():
        return {"error": "The NVIDIA driver is loaded. Unload it, then press "
                         "this button again."}
    if bound:
        return {"error": f"driver '{bound}' is bound to {bdf} — unload "
                         "it before resetting the ECC counters"}
    if body.get("dry_run"):
        return {"ok": True, "dry_run": True, "method": "flash"}
    if body.get("confirm") is not True:
        return {"error": "confirm required — this erases the card's ECC "
                         "error history"}
    if not nvflash_bin():
        return {"error": "nvflash not found — vendored host/bin/nvflash "
                         "missing and no nvflash_path/PATH entry"}
    journal = _journal_path()
    with _driver_hold():
        entry, bad = inforom_backup_run(bdf, journal)
        if bad:
            return {"error": f"refusing ECC reset — InfoROM backup failed: {bad}"}
        saved = entry["path"]
        base = saved[:-4] if saved.endswith(".ifr") else saved
        files = (base + "-no-ecc.ifr", base + "-blank-ecc.ifr")
        try:
            with open(saved, "rb") as f:
                without, blank, changed = _ecc_reset_images(f.read())
            if not changed:
                return {"ok": True, "method": "flash", "original": saved,
                        "note": "The counters are already zero. Nothing was "
                                "written."}
            for path, image in zip(files, (without, blank)):
                with open(path, "wb") as f:
                    f.write(image)
        except (ValueError, OSError) as e:
            return {"ok": False, "original": saved,
                    "error": f"Nothing was written: {e}."}
        journal_append(journal, "inforom_ecc_reset", method="flash",
                       step="flash", **journal_card_fields(bdf))
        res = {"ok": False, "method": "flash", "original": saved,
               "steps": [], "output": ""}

        def write(name, path):
            r = inforom_flash_api({"file": path, "confirm": True, "bdf": bdf,
                                   "patch_ids": body.get("patch_ids") is True})
            res["steps"].append({"name": name, "ok": bool(r.get("ok"))})
            res["output"] += (r.get("output_tail") or "") + "\n"
            return r

        r = write("Remove the old ECC record", files[0])
        if not r.get("ok"):
            still = _has_ecc_record((r.get("verify") or {}).get("readback"))
            res["error"] = (
                "The card kept its old ECC record, so the counters were not "
                "cleared. Nothing more was written." if still else
                "The old ECC record is gone, but the card reads back something "
                "else than was written. Do not turn the computer off and do "
                "not flash again. Save a Support bundle and ask for help."
                if still is False else
                r.get("error") or "The first write failed. Nothing more was "
                "written. Read the output before you try again.")
            return res
        r = write("Add an empty ECC record", files[1])
        if not r.get("ok"):
            res["error"] = ("The old counters are gone, but the empty ECC "
                            "record was not written. Do not turn the computer "
                            "off. Press InfoROM patch for ECC to add it."
                            + (f" ({r['error']})" if r.get("error") else ""))
            return res
        res["ok"] = True
        res["note"] = ("Restart the computer. The driver then shows the "
                       "counters at zero.")
        return res


# ---------------------------------------------------------------- self-update
UPDATE = {"ts": 0.0, "res": None}          # 60 s cache, one ls-remote/min


def _code_root():
    """The host/ dir on PYTHONPATH (repo root is its parent)."""
    return os.path.dirname(os.path.dirname(
        os.path.dirname(os.path.abspath(__file__))))


def _git(repo):
    """Start of a git command on the console's own checkout. The service runs
    as root on a folder the user cloned, and git refuses a folder of another
    owner ("dubious ownership"). Under sudo it accepts the SUDO_UID owner, but
    systemd sets neither that nor HOME, so root's global git settings are not
    read either. Trust this one folder, for this command only."""
    return ["git", "-c", "safe.directory=" + os.path.realpath(repo),
            "-C", repo]


def deployed_sha():
    """Honest provenance: LIVE git HEAD wins whenever the deploy is a git
    checkout; the .git_sha artifact is the fallback for NON-GIT deploys
    only. Trusting the artifact first was the bench lie: after an out-of-band
    reset the stale file reported 9dd9ef0 while HEAD actually ran c5df9cf,
    and the pill sold GitHub's tip as an update against that phantom old
    current (a downgrade). A short sha is 7 hex chars — validate, never
    trust arbitrary merged-stderr output (\"fatal: ...\" starts with the
    hex char 'f')."""
    repo = os.path.dirname(_code_root())
    if os.path.isdir(os.path.join(repo, ".git")):
        out = sh([*_git(repo), "rev-parse", "--short=7", "HEAD"],
                 timeout=8)
        if out and len(out) >= 7 and all(c in "0123456789abcdef"
                                         for c in out[:7]):
            return out[:12]
    p = os.path.join(_code_root(), ".git_sha")
    try:
        with open(p) as f:
            s = f.read().strip()
        if s:
            return s[:12]
    except OSError:
        pass
    return None


def _rev_count(repo, revspec, timeout=30):
    """int commit count of `git rev-list --count <revspec>`, or None when
    the command failed or its output is not a count (merged stderr, a
    timeout marker, ...). Never guess a count from a broken read."""
    out = sh([*_git(repo), "rev-list", "--count", revspec],
             timeout=timeout)
    s = (out or "").strip()
    return int(s) if s.isdigit() else None


def _guard_audit(kind, sha, reason):
    """Audit line for EVERY update-guard event (75 review must-fix 2):
    the rejected sha + the reason are persisted twice — fsync'd JSONL
    journal AND the user-action log. The central POST ulog covers apply
    refusals at the HTTP layer, but the check side is a GET and in-
    process callers never reach it, so the guard journals its own trace
    (the 69 forensics could only reconstruct refused foreign shas from
    scraps precisely because no such line existed)."""
    try:
        journal_append(_journal_path(), "console_update_guard",
                       kind=kind, sha=sha, reason=reason)
    except OSError:
        pass
    ulog(f"update-guard {kind} sha={sha} — {reason}")


def update_check_api(force=False):
    """GET /api/update/check — REAL behindness vs the update branch tip.
    Cached 60 s (the GUI polls on load + every 10 min). ls-remote first
    (one cheap round-trip): same sha -> up_to_date, no fetch. Otherwise
    fetch the branch into a PRIVATE ref (never the shared FETCH_HEAD)
    and count with rev-list:
    update_available ONLY when behind>0 and ahead==0. A build AHEAD of
    the remote (dev bench) is dev_ahead — an 'update' there would be a
    downgrade; both sides ahead is diverged. A failed fetch/count is
    unknown_diff and still advertises update_available: a possible real
    update is never silently hidden. Keys current/remote/url/branch stay
    exactly as before for existing clients."""
    now = time.time()
    if not force and UPDATE["res"] and now - UPDATE["ts"] < 60:
        return dict(UPDATE["res"], cached=True)
    cur = deployed_sha()
    url, br = CFG["update_url"], CFG["update_branch"]
    repo = os.path.dirname(_code_root())      # same repo update_apply uses
    out = sh(["git", "ls-remote", url, f"refs/heads/{br}"], timeout=20)
    parts = out.split() if out else []
    tip = parts[0] if parts else ""
    if (len(parts) >= 2 and len(tip) == 40
            and all(c in "0123456789abcdef" for c in tip)):
        remote = tip[:12]
        if cur and cur[:7] == remote[:7]:
            res = {"current": cur, "remote": remote, "url": url,
                   "branch": br, "status": "up_to_date", "behind": 0,
                   "ahead": 0, "update_available": False}
        else:
            base = {"current": cur, "remote": remote, "url": url,
                    "branch": br}
            # FETCH_HEAD CLOBBER GUARD (12-08 05:06 bench downgrade): a
            # plain fetch rewrites the SHARED .git/FETCH_HEAD; the deploy
            # chain (`git fetch gitlab main && git reset --hard
            # FETCH_HEAD`) can read OUR fork value between its fetch and
            # its reset. Fetch into a private ref, NEVER write FETCH_HEAD,
            # and trust counts only when that ref provably holds THIS
            # fetch's ls-remote tip. refs/heads/<br> form kept: a
            # same-named tag must not make the fetch ambiguous.
            f = sh([*_git(repo), "fetch", "--quiet",
                    "--no-write-fetch-head", url,
                    f"+refs/heads/{br}:refs/update-check"], timeout=60)
            fetched = sh([*_git(repo), "rev-parse",
                          "refs/update-check"], timeout=8).strip()
            if len(fetched) != 40 or fetched != tip:
                # failed fetch over a stale private ref, or a tip this
                # fetch did not write: never count against foreign data
                f = ((f or "") + " fetched tip " + fetched[:12] +
                     " != remote tip " + tip[:12] + " (clobber guard)")
                behind = ahead = None
                # GET path: the central POST ulog never sees this — the
                # refused foreign sha + mismatch reason get their own
                # persistent line (75 review must-fix 2).
                _guard_audit("check-mismatch", fetched[:12],
                             f"Fetched sha {fetched[:12]} != ls-remote "
                             f"tip {tip[:12]} — counts refused "
                             f"(clobber guard)")
            else:
                behind = _rev_count(repo, "HEAD..refs/update-check")
                ahead = _rev_count(repo, "refs/update-check..HEAD")
            if behind is None or ahead is None:
                res = dict(base, status="unknown_diff", behind=None,
                           ahead=None, update_available=True,
                           error="could not count divergence vs " + url +
                                 " (" + br + "): " +
                                 ((f or "")[:160] or
                                  "git rev-list produced no count"))
            elif behind > 0 and ahead == 0:
                res = dict(base, status="update_available", behind=behind,
                           ahead=0, update_available=True)
            elif behind == 0 and ahead > 0:
                res = dict(base, status="dev_ahead", behind=0, ahead=ahead,
                           update_available=False)
            elif behind == 0 and ahead == 0:
                res = dict(base, status="up_to_date", behind=0, ahead=0,
                           update_available=False)
            else:
                res = dict(base, status="diverged", behind=behind,
                           ahead=ahead, update_available=True)
    else:
        res = {"current": cur, "url": url, "branch": br,
               "status": "unreachable",
               "error": "cannot reach " + url + " (" + br +
                        ") from this host: " + (out[:160] or "no output")}
    res["version"] = version_info()["version"]
    if res["status"] == "up_to_date":
        res["remote_version"] = res["version"]
    elif res.get("behind") is not None:
        # refs/update-check was proven above to hold the public commit
        m = re.search(r'^VERSION = "([\w.-]+)"', sh(
            [*_git(repo), "show",
             "refs/update-check:host/ga100vfi/version.py"], timeout=8) or "", re.M)
        res["remote_version"] = m.group(1) if m else None
    UPDATE["ts"], UPDATE["res"] = now, res
    return res


def _update_overwrites(repo, full):
    """Files in the checkout that git does not track but commit `full` does:
    the reset would replace them without asking."""
    def names(*args):
        return {n for n in sh([*_git(repo), *args, "-z"],
                              timeout=15).split("\0") if n}
    new = names("ls-tree", "-r", "--name-only", full)
    dirs = {n[:i] for n in new for i, c in enumerate(n) if c == "/"}
    return sorted(names("ls-files", "--others") & (new | dirs))


def update_apply_api(body=None):
    """POST /api/update/apply. The update restarts the console, so it never
    starts while a flash, backup or overclock job runs."""
    if not _flash_busy.acquire(blocking=False):
        return {"error": "a flash, backup or overclock job is running. Wait "
                         "for it to finish, then update"}
    try:
        return _update_apply(body)
    finally:
        _flash_busy.release()


def _update_apply(body=None):
    """Fetch update_url/branch, hard-reset the
    deployed checkout onto it, rewrite .git_sha, then self-re-exec (the
    systemd process image is replaced; the listening socket is
    CLOEXEC so the new image rebinds cleanly). Guards: real git
    checkout required; a campaign in flight refuses (the restart kills
    it); changed tracked files WITHOUT the .git_sha deploy artifact
    refuse (that is a dev checkout — uncommitted work would be
    destroyed). Extra files, such as a downloaded .uf2, survive the reset
    and only refuse when the new version has a file of the same name."""
    body = body or {}
    prev = deployed_sha()
    host_dir = _code_root()
    repo = os.path.dirname(host_dir)
    if not os.path.isdir(os.path.join(repo, ".git")):
        return {"error": "deployed tree is not a git checkout — "
                         "cannot self-update"}
    if GLITCH["running"]:
        return {"error": "campaign running — the update restart would "
                         "kill it; wait for it to finish"}
    has_artifact = os.path.exists(os.path.join(host_dir, ".git_sha"))
    dirty = sh([*_git(repo), "status", "--porcelain",
                "--untracked-files=no"], timeout=15)
    if dirty.strip() and not has_artifact and not body.get("force"):
        return {"error": "working tree has uncommitted changes and no "
                         ".git_sha deploy artifact — this looks like a dev "
                         "checkout; commit/stash first or pass force:true"}
    url, br = CFG["update_url"], CFG["update_branch"]
    # Pin the allowed landing sha BEFORE any repo op: the tip we may
    # land on is whatever ls-remote says now, proven by OUR own fetch.
    out = sh(["git", "ls-remote", url, f"refs/heads/{br}"], timeout=20)
    parts = out.split() if out else []
    tip = parts[0] if len(parts) >= 2 else ""
    # FETCH_HEAD CLOBBER GUARD: never write and never trust the SHARED
    # FETCH_HEAD — any concurrent fetch (the deploy chain's, or another
    # update_check) can rewrite it between our fetch and our reset (the
    # 12-08 05:06 downgrade landed on GitHub 5575e2d exactly that way).
    # Fetch into a private ref and reset onto the verified full sha.
    f = sh([*_git(repo), "fetch", "--quiet",
            "--no-write-fetch-head", url,
            f"+refs/heads/{br}:refs/update-apply"], timeout=120)
    full = sh([*_git(repo), "rev-parse", "refs/update-apply"],
              timeout=8).strip()
    new = full[:7]
    if (len(full) != 40
            or not all(c in "0123456789abcdef" for c in full)
            or full != tip):
        return {"error": "fetch failed: " + (f[:300] or
                "fetched tip " + full[:12] + " != remote tip " + tip[:12] +
                " (clobber guard: refusing a tip this fetch did not "
                "write)")}
    # Descendant-of-HEAD guard: reset is allowed ONLY onto a proven
    # strict fast-forward — behind>0 AND ahead==0 is exactly 'the fetched
    # tip is a descendant of HEAD'. dev_ahead keeps the legacy refusal
    # text; a diverged tip now refuses too (it used to reset sideways).
    # FAIL CLOSED (75 review must-fix 1): when the proof itself is
    # unobtainable (rev-list failed -> counts None) the guard must NOT
    # let the reset through on absence of evidence — only a PROVEN
    # descendant proceeds without force.
    behind = _rev_count(repo, "HEAD.." + full)
    ahead = _rev_count(repo, full + "..HEAD")
    if not body.get("force"):
        if behind == 0:
            _guard_audit("apply-not-behind", full[:12],
                         f"Reset refused: not behind remote tip "
                         f"(ahead: {ahead})")
            return {"error": "this build is not behind the remote (ahead: " +
                             str(ahead) + ") — refusing downgrade; pass "
                             "force only if intended"}
        if not (behind is not None and ahead is not None
                and behind > 0 and ahead == 0):
            _guard_audit("apply-not-descendant", full[:12],
                         f"Reset refused: unproven descendant of HEAD "
                         f"(behind: {behind}, ahead: {ahead})")
            return {"error": "fetched tip " + full[:12] + " is not a "
                             "descendant of HEAD (behind: " + str(behind) +
                             ", ahead: " + str(ahead) + ") — refusing; "
                             "pass force only if intended"}
        lost = _update_overwrites(repo, full)
        if lost:
            return {"error": "the update would overwrite your own file " +
                             ", ".join(lost[:5]) +
                             " — move it out of the console folder, then "
                             "press Update again"}
    r = sh([*_git(repo), "reset", "--hard", full], timeout=60)
    if sh([*_git(repo), "rev-parse", "--short=7", "HEAD"],
          timeout=8).strip()[:7] != new[:7]:
        return {"error": "reset failed: " + (r[:300] or "unknown")}
    try:
        with open(os.path.join(host_dir, ".git_sha"), "w") as fh:
            fh.write(new + "\n")
    except OSError:
        pass
    journal_append(_journal_path(), "console_update", sha=new, url=url,
                   branch=br)

    def _restart():
        try:
            os.execv(sys.executable,
                     [sys.executable, "-m", "ga100vfi.console"]
                     + sys.argv[1:])
        except OSError:
            pass
    threading.Timer(1.5, _restart).start()
    return {"ok": True, "sha": new, "previous": prev,
            "note": "service restarting in ~2 s — the page reloads itself "
                    "when the new version answers"}


# ---------------------------------------------------------------- gpu info
GPU_FIELDS = ["name", "driver_version", "memory.total", "memory.used",
              "utilization.gpu", "utilization.memory",
              "temperature.gpu", "power.draw", "power.limit",
              "fan.speed", "pcie.link.gen.current", "pcie.link.gen.max",
              "pcie.link.width.current", "clocks.sm", "clocks.mem", "pstate"]
# Older drivers do not know all of these, and one unknown name makes the whole
# query fail; it is then repeated without them.
GPU_EXTRA = ["temperature.memory", "ecc.mode.current", "ecc.mode.pending",
             "ecc.errors.corrected.volatile.total",
             "ecc.errors.uncorrected.volatile.total",
             "ecc.errors.corrected.aggregate.total",
             "ecc.errors.uncorrected.aggregate.total",
             "remapped_rows.correctable", "remapped_rows.uncorrectable",
             "remapped_rows.pending", "remapped_rows.failure"]


def _gpu_query(first=(), args=()):
    """(field names, nvidia-smi csv text)."""
    for extra in (GPU_EXTRA, []):
        names = [*first, *GPU_FIELDS, *extra]
        out = sh(["nvidia-smi", *args, "--query-gpu=" + ",".join(names),
                  "--format=csv,noheader,nounits"], timeout=10) or ""
        if "not a valid field" not in out.lower():
            break
    return names, out


def gpu_info(bdf=None):
    bdf = bdf or effective_bdf(fd.find_ga100s()) or CFG["bdf"]
    if bdf is None:
        return {"nvidia": {"error": NO_GA100},
                "link": [], "apps": [], "bdf": None,
                "ts": datetime.now().isoformat(timespec="seconds")}
    if not valid_bdf(bdf) \
            and bdf not in {g["bdf"] for g in nvidia_gpu_bdfs()}:
        return {"nvidia": {"error": f"{bdf} is not a GPU on this host"},
                "link": [], "apps": [], "bdf": bdf,
                "ts": datetime.now().isoformat(timespec="seconds")}
    # NVML wants the 8-hex-digit domain form for --id; slot keeps lspci happy
    nvml_id = "00000000:" + bdf.split(":", 1)[1] if bdf.count(":") == 2 else bdf
    slot = bdf.split(":", 1)[1] if bdf.count(":") == 2 else bdf
    # NEVER call nvidia-smi/NVML while the module is absent: NVML auto-loads
    # nvidia via udev, silently undoing a deliberate unload (bench fuse work
    # requires the driver OFF). lspci is safe and still reported.
    if not os.path.exists("/sys/module/nvidia"):
        link = [l.strip() for l in sh(["lspci", "-s", slot, "-vv"]).splitlines()
                if "LnkSta:" in l or "LnkCap:" in l]
        return {"nvidia": {"error": "driver not loaded — nvidia-smi skipped "
                                   "(NVML would auto-load the driver)"},
                "link": link, "apps": [], "driver_loaded": False, "bdf": bdf,
                "ts": datetime.now().isoformat(timespec="seconds")}
    names, out = _gpu_query(args=["--id=" + nvml_id])
    nvidia = {}
    first = out.splitlines()[0] if out else ""
    if "," in first and not first.lower().startswith(("no devices", "nvidia-smi")):
        vals = [v.strip() for v in first.split(",")]
        nvidia = dict(zip(names, vals))
        if bdf in fd.find_ga100s():
            nvidia["clocks.mem"] = gpu_memory_clock(
                bdf, nvidia.get("clocks.mem"))
            nvidia["temperature.hotspot"] = gpu_hotspot(
                bdf, nvidia.get("temperature.gpu"))
    else:
        nvidia = {"error": first or "nvidia-smi failed"}
    link = [l.strip() for l in sh(["lspci", "-s", slot, "-vv"]).splitlines()
            if "LnkSta:" in l or "LnkCap:" in l]
    apps = []
    aout = sh(["nvidia-smi", "--id=" + nvml_id,
               "--query-compute-apps=pid,process_name,used_memory",
               "--format=csv,noheader,nounits"], timeout=10) or ""
    for line in aout.splitlines():
        p = [x.strip() for x in line.split(",")]
        if len(p) >= 3:
            user = (sh(["ps", "-o", "user=", "-p", p[0]], timeout=5) or "").strip()
            apps.append({"pid": p[0], "user": user or "?",
                        "cmd": p[1], "mem": p[2]})
    return {"nvidia": nvidia, "link": link, "apps": apps, "bdf": bdf,
            "ts": datetime.now().isoformat(timespec="seconds")}


def dmesg_tail(n=80):
    """Live GPU-relevant dmesg tail (nvidia/NVRM/Xid + this card's slot)."""
    bdf = effective_bdf(fd.find_ga100s()) or CFG["bdf"]
    slot = bdf.split(":", 1)[1] if bdf and bdf.count(":") == 2 else bdf
    pat = re.compile(r"nvidia|NVRM|Xid|ga100"
                     + (r"|" + re.escape(slot) if slot else ""), re.I)
    out = sh(["dmesg", "-T"], timeout=10) or ""
    return [l for l in out.splitlines() if pat.search(l)][-n:]


def live_snapshot():
    """The /api/live default-card answer as a dict — shared by the route and
    the support bundle so both carry the identical live view (a paused or
    error snapshot is a valid answer, not a bundle failure)."""
    with state_lock:
        snap = dict(STATE)
    if snap.get("paused"):
        return enrich_paused(snap)
    if "error" in snap or snap.get("status") is None:
        err = {"error": snap.get("error", "no probe yet")}
        if snap.get("default_note"):
            err["default_note"] = snap["default_note"]
        return err
    if "serial_source" not in snap:  # mock snapshots carry no probe serial
        bdf = snap.get("bdf") or effective_bdf(fd.find_ga100s())
        snap["serial"], snap["serial_source"] = (
            card_serial(bdf) if bdf else (None, "unavailable"))
    return snap


# ----------------------------------------------------------- support bundle
BUNDLE_TAIL = 2 << 20        # per-log tail cap (console.log, goldilocks.jsonl)
BUNDLE_DUMP_KEEP = 5         # newest dump dirs bundled
BUNDLE_CAP = 25 << 20        # total uncompressed cap; overflow drops oldest
GA100_DEVS = ("10de:20c2", "10de:20b5", "10de:2082")


def _tail_bytes(path, cap):
    """Last cap bytes of a file — state-dir logs grow unbounded."""
    with open(path, "rb") as f:
        f.seek(0, os.SEEK_END)
        f.seek(max(0, f.tell() - cap))
        return f.read()


def _bundle_dump_dirs():
    """Dump dirs under dumps_dir() that hold a dump.json, oldest mtime first.
    os.walk covers every layout ever written: dumps/sn-<serial>/<ts> and
    dumps/bdf-<bdf>/<ts> (serial-keyed, current), plus the historical
    dumps/<ts> for the default BDF and dumps/<bdf>/<ts> for the others."""
    dirs = [dp for dp, _, files in os.walk(dumps_dir())
            if "dump.json" in files]
    return sorted(dirs, key=os.path.getmtime)


def _target_bdf(bdf=None):
    """BDF the per-card endpoints should resolve: the explicitly requested
    one when it is a detected GA100 (the UI's GPU selector), else the
    effective default. Never a ghost: a stale selection falls back."""
    det = fd.find_ga100s()
    if bdf:
        entries = [d.get("bdf") if isinstance(d, dict) else d for d in det]
        if bdf in entries:
            return bdf
    return effective_bdf(det)


def present_card_serial(bdf=None):
    """Serial of the card present now at the target BDF (selected card when
    given, else the default-target card), or None when no GA100 is detected
    or the serial can't be read."""
    bdf = _target_bdf(bdf)
    if not bdf:
        return None
    serial, _src = card_serial(bdf)
    return serial


def dumps_list(bdf=None):
    """GET /api/dumps — every saved dump, newest first, for the history
    browser. `current` marks dumps of the CARD selected now — chip key
    first (the 124 witness, computed lazily from the dump's own rows),
    serial only as the secondary key for keyless legacy dumps (task-129
    owner-scope rule, inventory 130 row 3: the serial alone must never
    call a foreign chip's dump 'this card'). Every entry also carries
    `chip`, `card_kind` and `bucket` ('serial' = sn-<serial> card bucket,
    'slot' = bdf-<bdf> bucket — dumps filed by slot because the serial
    was unreadable at capture time: unverifiable where they came from,
    the client lists them ONLY under 'other cards in this slot' unless
    their rows yield the live chip key — inventory 130 row 4), and
    `foreign` (chip witness present and different from the live card AND
    the serial is not the live card's — never shown as this card's
    history). `read_state_mismatch` (task 223): chip witness differs but
    the serial IS the live card's — this card in a different fuse/read
    state, own history with a caveat, never foreign. `read_stable` /
    `read_passes` echo the dump's capture certification (certify_sweep);
    absent on legacy dumps. An unreadable dump dir becomes
    an {dir, unreadable} entry — one bad dir never 500s the listing."""
    cur = present_card_serial(bdf)
    live, _src = live_chip(_target_bdf(bdf) or CFG["bdf"])
    out = []
    for dd in reversed(_bundle_dump_dirs()):
        rel = os.path.relpath(dd, dumps_dir())
        try:
            with open(os.path.join(dd, "dump.json")) as f:
                d = json.load(f)
        except (OSError, ValueError) as e:
            out.append({"dir": rel, "unreadable": str(e)})
            continue
        serial = d.get("serial")
        card = _dump_card_of(d)
        chip = card[1] if card[0] == "chip" else None
        chip_match = bool(live) and card == ("chip", live)
        # task 223 (HP incident): chip witness differs BUT the serial is
        # the live card's own — that is THIS card captured in a different
        # fuse/read state (a disturbed or stale read), not another card.
        # It rides the card's own history with an explicit read-state
        # caveat, never the foreign bucket (which hid the card's own
        # history behind ten ghost witnesses). Owner rules 129/130 stand:
        # chip is still the authority for `current`, and a different or
        # missing serial with a different chip stays foreign.
        same_serial = bool(serial) and serial == cur
        chip_differs = bool(live) and card[0] == "chip" and not chip_match
        foreign = chip_differs and not same_serial
        read_state_mismatch = chip_differs and same_serial
        bucket = ("slot" if rel.split(os.sep)[0].startswith("bdf-")
                  else "serial" if rel.split(os.sep)[0].startswith("sn-")
                  else "legacy")
        # 'current' is CHIP truth first; a slot-bucket dump without a
        # chip witness is never current (slot proves nothing — 130 row 4)
        current = (chip_match if (live and card[0] == "chip")
                   else bool(serial) and serial == cur and bucket != "slot")
        out.append({"dir": rel, "serial": serial,
                    "chip": chip, "card_kind": card[0],
                    "bucket": bucket, "foreign": foreign,
                    "read_state_mismatch": bool(read_state_mismatch),
                    "read_stable": d.get("read_stable"),
                    "read_passes": d.get("read_passes"),
                    "dumped": d.get("started"),
                    "driver_bound": bool(d.get("driver_bound")),
                    "verified": d.get("verified"),
                    "row_count": rows_read(d) or d.get("row_count"),
                    "current": bool(current)})
    return out


def _dump_dir_inside(rel):
    """(abs_path, error) — THE dumps-store traversal guard (task 222):
    the dir must resolve INSIDE dumps_dir (no ../ escape, no absolute
    path, symlink targets included). Shared verbatim by dumps_get and
    the saved-dump master-plan route so the two can never drift."""
    if not rel:
        return None, "dir required"
    root = os.path.realpath(dumps_dir())
    cand = os.path.realpath(os.path.join(root, rel))
    if not cand.startswith(root + os.sep):
        return None, "dir outside dumps store"
    return cand, None


def dumps_get(rel):
    """GET /api/dumps/get?dir=<rel> — one dump.json by dumps_dir-relative
    path. The path must resolve INSIDE dumps_dir (no ../ escape, no
    absolute path, symlink targets included); anything else is 404.
    Returns (http_code, payload)."""
    cand, err = _dump_dir_inside(rel)
    if cand is None:
        return 404, {"error": err}
    try:
        with open(os.path.join(cand, "dump.json")) as f:
            d = json.load(f)
    except FileNotFoundError:
        return 404, {"error": f"no dump.json under {rel}"}
    except OSError as e:
        return 404, {"error": f"dump unreadable: {e}"}
    except ValueError as e:
        return 422, {"error": f"dump.json invalid JSON: {e}"}
    d["dump_dir"] = cand
    # always present: the page merges a dump into the one it shows, so a
    # missing key would keep the previous dump's P2P state
    d["tail_rows"] = d.get("tail_rows") or {}
    d["p2p_rows"] = p2p_rows(d.get("rows") or {}, d["tail_rows"])
    # Task 27: the dump's own FF zone layout (same zone math as
    # /api/ff/layout) so the client can name exact burn rows while browsing
    # saved dumps with no card present.
    d["ff_layout"] = ff_layout_from_rows(d.get("rows"))
    # rev-123 B1: recompute memory ceilings from the dump's OWN
    # shadow + any embedded CFG1 readout — a legacy dump's 64/80
    # (A100 ×8 default) never reaches a renderer; without identity the
    # ceilings are honest nulls with a note.
    apply_mem_ceilings(d)
    return 200, d


def dumps_dedupe(apply=False):
    """POST /api/dumps/dedupe — drop saved dumps whose FUSE CONTENT is
    identical to another saved dump of the same card.

    'Practically the same' = same serial AND the same rows dict, compared
    over the fuse state only; timestamps, dmesg, lspci and every other
    capture metadata are ignored. Anything genuinely different is kept:
    one differing row, another card's serial (two stock cards can share
    rows — different dies, both kept), or a dump without a rows dict
    (content unprovable — never touched). Each identical group keeps its
    OLDEST dump (the first record; stock provenance reads that way) and
    the newer duplicates go. stock.json is a file beside the dump dirs,
    never a dump dir — untouched by construction. Dry-run by default;
    apply=True deletes. The die-ID gate survives: it resolves the newest
    same-serial dump with rows 8-15, and an identical older one carries
    the same rows."""
    root = dumps_dir()
    groups, skipped = {}, 0
    for dd in _bundle_dump_dirs():          # oldest first
        rel = os.path.relpath(dd, root)
        try:
            with open(os.path.join(dd, "dump.json")) as f:
                d = json.load(f)
        except (OSError, ValueError):
            skipped += 1
            continue
        rows = d.get("rows")
        if not isinstance(rows, dict) or not rows:
            skipped += 1                    # content unprovable: keep
            continue
        try:
            norm = {str(k): int(v) for k, v in rows.items()}
        except (TypeError, ValueError):
            skipped += 1
            continue
        key = hashlib.sha256(json.dumps(
            [d.get("serial"), norm, d.get("tail_rows") or {}],
            sort_keys=True).encode()).hexdigest()
        groups.setdefault(key, []).append((dd, rel, d))
    out_groups, removed, freed = [], [], 0
    for key, members in groups.items():
        if len(members) < 2:
            continue
        keep_dd, keep_rel, keep_d = members[0]
        dups = []
        for dd, rel, d in members[1:]:
            size = sum(os.path.getsize(os.path.join(dp, fn))
                       for dp, _, fns in os.walk(dd) for fn in fns)
            freed += size
            entry = {"dir": rel, "dumped": d.get("started"),
                     "bytes": size,
                     "driver_bound": bool(d.get("driver_bound"))}
            dups.append(entry)
            if apply:
                shutil.rmtree(dd)
                removed.append(rel)
        g = {"key": key[:12], "serial": members[0][2].get("serial"),
             "row_count": rows_read(members[0][2]),
             "kept": keep_rel, "kept_dumped": keep_d.get("started"),
             "duplicates": dups}
        if apply:
            g["deleted"] = True
        out_groups.append(g)
    out_groups.sort(key=lambda g: g["kept_dumped"] or "", reverse=True)
    return {"dry_run": not apply, "groups": out_groups,
            "identical_groups": len(out_groups),
            "duplicates": sum(len(g["duplicates"]) for g in out_groups),
            "removed": removed, "freed_bytes": freed,
            "skipped_uncomparable": skipped}


# ------------------------------------------------------------ pico flash
FIRMWARE_DIR = os.path.normpath(os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "..", "..", "..", "firmware"))


def _pico_bootsel_drive():
    """A Pico/Pico2 BOOTSEL mass-storage (RPI-RP2 on RP2040, RP2350 on
    RP2350) present on this host: (dev, label) or (None, None)."""
    out = sh(["lsblk", "-rno", "NAME,LABEL,FSTYPE"])
    if out.startswith("<<"):
        return None, None
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[1].upper() in ("RPI-RP2", "RP2350"):
            return "/dev/" + parts[0], parts[1]
    return None, None


def _pico_boot_bootsel(port):
    """Send 'b' — the firmware's own reboot-into-BOOTSEL. None on success,
    an error string otherwise."""
    try:
        import serial
        s = serial.Serial(port, 115200, timeout=1)
        try:
            s.write(b"b\n")
            time.sleep(0.4)
        finally:
            s.close()
        return None
    except Exception as e:
        return f"cannot open pico port {port}: {e}"


def _pico_mount(dev, mnt):
    if not sh(["mount", dev, mnt]).startswith("<<") and os.path.ismount(mnt):
        return None
    sh(["sudo", "-n", "mount", dev, mnt])
    return None if os.path.ismount(mnt) else f"mount {dev} on {mnt} failed"


def _pico_umount(mnt):
    sh(["sync"])
    if not sh(["umount", mnt]).startswith("<<") and not os.path.ismount(mnt):
        return True
    sh(["sudo", "-n", "umount", mnt])
    return not os.path.ismount(mnt)


def pico_flash_api(body):
    """POST /api/pico/flash — flash a firmware .uf2 into the Pico 2 from
    the console. Sends 'b' to the pico port (the firmware's BOOTSEL
    reboot) unless a BOOTSEL drive is already up, waits for the RP2
    mass-storage, mounts it, copies the .uf2 (the drive auto-detaches and
    the board reboots on write), then reopens the serial port and reads
    the firmware banner back — the console reports what actually RUNS on
    the board, not just 'copy succeeded'. The console host needs no
    toolchain: build the .uf2 on a workstation and drop it at
    <repo>/firmware/build/pwmvid.uf2 (or the state dir)."""
    port = str(body.get("port") or "/dev/ttyACM0")
    # Owner rule: never flash while the card is Goldilocks — the BOOTSEL
    # reboot drops the VRM hand-off and the held window with it.
    bdf, _ = resolve_target()
    if bdf:
        try:
            if gpu_state(bdf).get("goldilocks"):
                return {"error": "card is Goldilocks — flashing the pico "
                                 "reboots it and drops the VRM hand-off; "
                                 "revert or power-cycle first"}
        except Exception:
            pass
    uf2 = str(body.get("uf2") or "").strip()
    cands = ([uf2] if uf2 else []) + [
        os.path.join(CFG.get("state_dir") or "/tmp", "pwmvid.uf2"),
        os.path.join(FIRMWARE_DIR, "build", "pwmvid.uf2"),
        os.path.join(FIRMWARE_DIR, "pwmvid.uf2")]
    uf2 = next((c for c in cands if os.path.isfile(c)), None)
    if not uf2:
        return {"error": "no firmware .uf2 on this host — build one "
                         "(cmake -DPICO_BOARD=pico2_w … && make pwmvid.uf2) "
                         "and place it at " + cands[-1] + " or "
                         + os.path.join(CFG.get("state_dir") or "/tmp",
                                        "pwmvid.uf2")}
    steps = []
    dev, label = _pico_bootsel_drive()
    if dev is None:
        err = _pico_boot_bootsel(port)
        if err:
            return {"error": err + " — and no BOOTSEL drive is present; "
                                   "hold BOOTSEL while reconnecting the "
                                   "Pico, then retry", "steps": steps}
        steps.append(f"sent 'b' to {port} — rebooting into BOOTSEL")
        for _ in range(40):
            time.sleep(0.5)
            dev, label = _pico_bootsel_drive()
            if dev:
                break
    if dev is None:
        return {"error": "no RP2 BOOTSEL drive appeared within 20 s",
                "steps": steps}
    steps.append(f"BOOTSEL drive {dev} ({label}) is up")
    mnt = os.path.join(tempfile.gettempdir(), "ga100vfi-flash")
    os.makedirs(mnt, exist_ok=True)
    if not os.path.ismount(mnt):
        err = _pico_mount(dev, mnt)
        if err:
            return {"error": err, "steps": steps}
    try:
        shutil.copyfile(uf2, os.path.join(mnt, os.path.basename(uf2)))
        steps.append(f"wrote {os.path.basename(uf2)} "
                     f"({os.path.getsize(uf2)} bytes) — drive auto-detaches")
    except OSError as e:
        return {"error": f"copy to {mnt} failed: {e}", "steps": steps}
    finally:
        if not _pico_umount(mnt):
            steps.append("warning: unmount did not settle — the Pico "
                         "re-enumerates anyway; recheck the drive")
    banner = None
    for _ in range(20):
        time.sleep(0.5)
        try:
            import serial
            s = serial.Serial(port, 115200, timeout=1)
            try:
                time.sleep(0.3)
                s.reset_input_buffer()
                s.write(b"v\n")
                time.sleep(0.4)
                banner = s.read(400).decode(errors="replace").strip()
            finally:
                s.close()
            if banner:
                break
        except Exception:
            banner = None
    return {"flashed": True, "uf2": uf2, "steps": steps, "banner": banner,
            "fw_marker": "lab-psr1" in (banner or ""),
            "note": ("banner read back over " + port if banner else
                     port + " did not come back within 10 s — check the "
                           "port name / rescan")}


# ------------------------------------------------------- stock baseline
def stock_path(serial):
    return os.path.join(dumps_dir(), f"sn-{serial}", "stock.json")


def seed_stock_baseline(serial, d):
    """First dump saved for a card serial becomes that card's STOCK
    baseline — the stock view's reference, replacing the old hardcoded
    CMP 170HX SKU template (a virgin card with different fuses showed a
    phantom "pre-glitch vs now" difference, bench-host 2026-11-23). Never
    overwritten: O_EXCL so a race can't clobber the first record. Only
    full_dump seeds (driver-bound guarded captures are UNVERIFIED). A
    failed baseline write never fails the dump."""
    if not serial:
        return
    d = dict(d)
    d["stock_provenance"] = (
        "first dump seen for this serial at "
        f"{d.get('started') or datetime.now().isoformat(timespec='seconds')}")
    path = stock_path(serial)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    try:
        fd_ = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    except FileExistsError:
        return
    except OSError:
        return
    try:
        with os.fdopen(fd_, "w") as f:
            json.dump(d, f, default=str)
    except OSError:
        try:
            os.unlink(path)   # never leave a truncated baseline
        except OSError:
            pass


def stock_api(bdf=None, serial=None):
    """GET /api/stock — the stock baseline of the card whose DATA is on
    screen: ?serial= (the displayed dump's board serial — the baseline key)
    wins; else ?bdf= (the UI's GPU selector); else the effective default.
    Returns {serial, stock, provenance, is_current}. `stock` is null with a
    `reason` when no GA100 is present, its serial is unreadable, or no
    baseline has been recorded for it yet.

    Task-129 owner-scope chip guard (inventory 130 row 25): the baseline
    file is serial-keyed with a bdf->serial fallback — after a serial
    re-label a slot's serial can name ANOTHER chip's baseline. When the
    displayed card is the CURRENT card and both chip witnesses exist and
    disagree, the baseline is never served inline: it is reported
    foreign (stock null + chip_mismatch, the file named in the reason)
    so the client can only show it under a labelled other-cards note.
    Baselines without a chip stamp (pre-124 files) stay served with
    `chip: null` — serial remains their only (secondary) authority."""
    if serial:
        serial = str(serial).strip()
    if not serial:
        bdf = _target_bdf(bdf)
        if not bdf:
            return {"serial": None, "stock": None, "provenance": None,
                    "is_current": False, "reason": NO_GA100}
        serial, _src = card_serial(bdf)
    else:
        bdf = _target_bdf(bdf)
    is_cur = bool(serial) and serial == present_card_serial(bdf)
    if not serial:
        return {"serial": None, "stock": None, "provenance": None,
                "is_current": False,
                "reason": "card serial unreadable — the stock baseline is "
                          "keyed by board serial"}
    try:
        with open(stock_path(serial)) as f:
            stock = json.load(f)
    except FileNotFoundError:
        return {"serial": serial, "stock": None, "provenance": None,
                "is_current": is_cur,
                "reason": "no stock baseline recorded yet — this dump is "
                          "the first record"}
    except (OSError, ValueError) as e:
        return {"serial": serial, "stock": None, "provenance": None,
                "is_current": is_cur, "reason": f"stock.json unreadable: {e}"}
    base_chip = stock.get("chip")
    live = None
    if is_cur:
        try:
            live = live_chip(_target_bdf(bdf) or CFG["bdf"])[0]
        except Exception:
            live = None
    if is_cur and base_chip and live and base_chip != live:
        # chip witnesses disagree: this file belongs to another card
        # that once answered to this serial — never inline as this
        # card's stock baseline (130 row 25)
        return {"serial": serial, "stock": None, "provenance": None,
                "is_current": is_cur, "chip": base_chip,
                "chip_mismatch": True,
                "reason": f"stock baseline {stock_path(serial)} was "
                          "recorded for a DIFFERENT chip key — it belongs "
                          "to another card that carried this serial; shown "
                          "only as other-cards data, never as this "
                          "card's stock"}
    return {"serial": serial, "stock": stock, "is_current": is_cur,
            "chip": base_chip,
            "provenance": stock.get("stock_provenance")}


def interpretation_txt(dumps):
    """Re-run fusedump.tpc_summary(shadow, hexnonzero) on every bundled dump
    so a developer can replay the interpretation offline against the very
    bytes shipped in the archive. dumps: [(member_path, dump_dict)]."""
    L = ["INTERPRETATION TRACE — fusedump.tpc_summary(shadow, hexnonzero)",
         "re-run at bundle build time on each dump bundled under support/.",
         "To replay: json.load the dump.json, pass its 'shadow' and",
         "'hexnonzero' keys to ga100vfi.fusedump.tpc_summary — the totals",
         "and per-GPC lines below must match. The defect-source line names",
         "which input actually fed the ceilings: the FF per-GPC words read",
         "out of the hex window (ground truth, TPC_DEFECT_FF) or, for old",
         "dumps with no FF addresses in the window, the shadow keys",
         "(legacy — captured from the runtime word).", ""]
    for member, d in dumps:
        shadow = d.get("shadow") or {}
        hexwin = d.get("hexnonzero") or []
        haddrs = {a & 0xFFFFFFFF for a, _ in hexwin}
        ff_seen = sorted(haddrs & set(fd.TPC_DEFECT_FF.values()))
        src = ("FF words from hex window ("
               + " ".join(f"0x{a:06x}" for a in ff_seen) + ")"
               if ff_seen else "shadow keys (legacy)")
        t = fd.tpc_summary(shadow, hexwin)
        tot = t["totals"]
        L.append(f"=== {member} ===")
        L.append(f"bdf: {d.get('bdf')}  serial: {d.get('serial')} "
                 f"(source: {d.get('serial_source', 'not recorded in this dump')})"
                 f"  started: {d.get('started')}")
        if d.get("driver_bound"):
            L.append("driver_bound: True — UNVERIFIED (driver-bound guarded "
                     "capture; passes_agree: "
                     f"{d.get('passes_agree')})")
        L.append(f"defect source: {src}")
        L.append(f"totals: sm_now={tot['sm_now']} sm_max={tot['sm_max']} "
                 f"sm_defective={tot['sm_defective']} "
                 f"sm_recoverable={tot['sm_recoverable']} "
                 f"tpc_defective={tot['tpc_defective']} "
                 f"tpc_recoverable={tot['tpc_recoverable']}")
        for g in t["gpcs"]:
            if not g.get("available"):
                L.append(f"gpc{g['gpc']}: no data")
                continue
            L.append(f"gpc{g['gpc']}: sm_now={g['sm_now']} "
                     f"sm_max={g['sm_max']} "
                     f"tpc_defective={g['tpc_defective']} "
                     f"tpc_recoverable={g['tpc_recoverable']} "
                     f"def=0x{g['def']:02x} eff=0x{g['eff']:02x} "
                     f"gpc_defective={1 if g['gpc_defective'] else 0} "
                     f"gpc_disabled={1 if g['gpc_disabled'] else 0}")
        L.append(f"ceilings: {json.dumps(d.get('ceilings'), sort_keys=True)}")
        L.append(f"crc_ok: {d.get('crc_ok')}  "
                 f"fingerprint: {d.get('fingerprint')}")
        L.append("")
    return ("\n".join(L) + "\n").encode()


def lspci_ga100_stanzas(text):
    """GA100 stanzas from `lspci -nn -vv` output: split on first-column
    lines, keep those whose first line carries a GA100 hex ID. Plain
    `lspci -vv` prints no hex IDs (bench-host bundle, 2026-11-22) — -nn puts
    '[10de:20b5]' on the stanza's first line, which is what we match."""
    stanzas, cur = [], []
    for ln in text.splitlines():
        if ln and not ln[0].isspace():
            if cur:
                stanzas.append(cur)
            cur = [ln]
        elif cur:
            cur.append(ln)
    if cur:
        stanzas.append(cur)
    return [st for st in stanzas
            if any(f"[{dev}]" in st[0] for dev in GA100_DEVS)]


def system_txt():
    """lspci -nn -vv stanzas for GA100 device IDs + GPU-relevant dmesg tail.
    sh() tolerates missing binaries or permissions (returns '<<...>>' text)."""
    out = ["$ lspci -nn -vv  (stanzas matching "
           + " ".join(f"[{d}]" for d in GA100_DEVS) + ")"]
    found = lspci_ga100_stanzas(sh(["lspci", "-nn", "-vv"]) or "")
    for st in found:
        out.extend(st)
    if not found:
        out.append("(no GA100 device stanzas on this host)")
    out.append("")
    out.append("$ dmesg -T  (lines matching nvrm|nvidia|20c2|20b5, tail 200)")
    pat = re.compile(r"nvrm|nvidia|20c2|20b5", re.I)
    raw = (sh(["dmesg", "-T"]) or "").splitlines()
    hits = [l for l in raw if pat.search(l)][-200:]
    out.extend(hits or ["(no matching lines — dmesg unavailable or clean)"])
    return ("\n".join(out) + "\n").encode()


SMI_FIELDS = ("index,name,serial,vbios_version,driver_version,compute_cap,"
              "clocks.sm,clocks.mem,power.limit,"
              "pcie.link.gen.current,pcie.link.width.current")

# The SM-count field name is not in nvidia-smi's query vocabulary on any
# driver (bench-host, 620.70.06, 2026-11-22): the whole query errored on it.
SMI_SM_NOTE = ("# SM count: see live_snapshot.json / interpretation.txt "
               "(SM count is a CUDA/NVML attribute, not an nvidia-smi "
               "query field)")


def nvidia_smi_txt(bdfs):
    """nvidia-smi snapshot for the bundle's BDFs. Never call nvidia-smi
    with the module absent: NVML auto-loads nvidia via udev, undoing a
    deliberate unload (see gpu_info)."""
    if not os.path.exists("/sys/module/nvidia"):
        return "driver unbound \u2014 nvidia-smi not applicable\n".encode()
    out = ["$ nvidia-smi --id=<bdf> --query-gpu=" + SMI_FIELDS
           + " --format=csv"]
    for bdf in sorted(bdfs):
        # NVML wants the 8-hex-digit domain form for --id (see gpu_info)
        nvml_id = ("00000000:" + bdf.split(":", 1)[1]
                   if bdf.count(":") == 2 else bdf)
        res = sh(["nvidia-smi", "--id=" + nvml_id,
                  "--query-gpu=" + SMI_FIELDS, "--format=csv"], timeout=15)
        first = res.splitlines()[0] if res else ""
        if res.startswith("<<") or "," not in first \
                or first.lower().startswith(("no devices", "nvidia-smi")):
            out.append(f"{bdf}: nvidia-smi unavailable: {res or 'no output'}")
        else:
            out.append(f"# {bdf}")
            out.append(res)
    out.append(SMI_SM_NOTE)
    return ("\n".join(out) + "\n").encode()


# state files a support case needs beyond the original ones
SUPPORT_STATE = ("campaign.log", "last-check.json", "last-burn.json",
                 "shot-ledger.json", "cold-reboot-last.json",
                 "overclock_log.json", "overclock_applied.json",
                 "overclock_presets.json", "overclock_bench.json",
                 "overclock_stress.json")


def support_extras(add, note):
    """The computer, driver, logs and newer features. add(path, bytes);
    note(path, reason) names what could not be collected."""
    cards = fd.find_ga100s()

    def put(path, fn):
        data, err = fr_isolated(fn)
        if err:
            note(path, err)
        else:
            add(path, data if isinstance(data, bytes)
                else support.mask(data).encode() if isinstance(data, str)
                else json.dumps(data, indent=1, default=str).encode())
    put("computer.txt", support.computer)
    put("driver.txt", support.driver)
    put("crashes.txt", lambda: support.crashes(cards))
    put("state-folder.txt", lambda: support.files(CFG["state_dir"]))
    put("gpus.json", gpus_all)
    put("driver-state.json", driver_state)
    put("memory-window.json", memory_window_status)
    put("overclock-status.json", oc_status)
    names, err = fr_isolated(lambda: support.logs(cards))
    if err:
        note("system-log/", err)
    for path, fn in (names or {}).items():
        put(path, fn)
    for name in SUPPORT_STATE:
        p = _state_file(name)
        if os.path.exists(p):       # absent only means it was never used
            put(name, lambda p=p: _tail_bytes(p, BUNDLE_TAIL))
    for bdf in cards:
        serial, err = fr_isolated(lambda b=bdf: card_serial(b)[0])
        p = os.path.join(dumps_dir(), f"sn-{serial}", "stock.json")
        if serial and os.path.exists(p):
            put(f"dumps/sn-{serial}/stock.json",
                lambda p=p: _tail_bytes(p, BUNDLE_TAIL))
    flash = sorted(glob.glob(os.path.join(CFG["state_dir"], "*-backups", "*",
                                          "nvflash.log")),
                   key=os.path.getmtime)[-5:]
    for p in flash:
        put(os.path.relpath(p, CFG["state_dir"]),
            lambda p=p: _tail_bytes(p, 256 << 10).decode(errors="replace"))


def support_bundle():
    """Build the whole support tar.gz in memory and return (bytes, filename).
    Everything is read-only; a failure anywhere raises and the caller sends
    500 + JSON — the client never sees a partial archive.

    Task 52: the bundle now rides the SAME facts layer as /api/full_report
    (report_facts + fr_components — one source of truth, one assembly):
    journal, live inventory decode, fuse layout zones, version block, the
    cached update verdict, user-actions tail, the hbm_info snapshot and
    pico/serial presence join the original artifacts. Every component is
    wrapped: ONE failing source becomes a manifest missing[] entry with a
    reason, never a failed bundle. The original members (console.log,
    goldilocks.jsonl, last-preview.json, newest dumps, live_snapshot,
    system.txt, nvidia_smi.txt, interpretation.txt, manifest.json), the
    route and the filename pattern are unchanged for old consumers."""
    warnings, truncated = [], []
    members = {}                       # path under support/ -> bytes

    for name in ("console.log", "goldilocks.jsonl", "last-preview.json"):
        p = _state_file(name)
        if not os.path.exists(p):
            warnings.append(f"{name} not present in state dir")
            continue
        try:
            members[name] = _tail_bytes(p, BUNDLE_TAIL)
        except OSError as e:
            warnings.append(f"{name} unreadable: {e}")
    lost = []
    support_extras(members.__setitem__, lambda p, why: lost.append(
        {"name": p, "path": p, "present": False, "bytes": 0, "error": why}))

    # newest BUNDLE_DUMP_KEEP dump dirs, emitted oldest first
    dump_dirs = _bundle_dump_dirs()
    if not dump_dirs:
        warnings.append("no complete dumps found in state dir "
                        "(dump.json missing in all dump dirs)")
    for old in dump_dirs[:-BUNDLE_DUMP_KEEP]:
        truncated.append(os.path.relpath(old, dumps_dir()))
    groups = []                        # (rel, {path: bytes}, dump_dict)
    for dd in dump_dirs[-BUNDLE_DUMP_KEEP:]:
        rel = os.path.relpath(dd, dumps_dir())
        try:
            raw = open(os.path.join(dd, "dump.json"), "rb").read()
            d = json.loads(raw)
        except (OSError, ValueError) as e:
            warnings.append(f"dumps/{rel}/dump.json unreadable: {e}")
            continue
        group = {f"dumps/{rel}/dump.json": raw}
        hw = os.path.join(dd, "hex_window_0x820000.txt")
        if os.path.exists(hw):
            group[f"dumps/{rel}/hex_window_0x820000.txt"] = _tail_bytes(
                hw, BUNDLE_TAIL)
        groups.append((rel, group, d))

    # size cap: drop oldest dump groups until the total fits
    size = sum(len(b) for b in members.values())
    size += sum(sum(len(b) for b in g[1].values()) for g in groups)
    while groups and size > BUNDLE_CAP:
        rel, group, _ = groups.pop(0)
        size -= sum(len(b) for b in group.values())
        truncated.insert(0, rel)

    bdfs = {CFG["bdf"]} if CFG["bdf"] else set()
    for rel, group, d in groups:
        members.update(group)
        if d.get("bdf"):
            bdfs.add(d["bdf"])

    # identity of the card in the slot right now, for per-dump labels
    cur_bdf = effective_bdf(fd.find_ga100s())
    cur_serial, cur_src = card_serial(cur_bdf) if cur_bdf else (None, "no-card")

    def dump_label(d):
        s = d.get("serial")
        if s is None:
            return "serial not recorded in this dump"
        if cur_serial and s == cur_serial:
            return "current card"
        return f"different card (serial {s})"

    members["live_snapshot.json"] = json.dumps(live_snapshot(),
                                               default=str).encode()
    members["system.txt"] = system_txt()
    members["nvidia_smi.txt"] = nvidia_smi_txt(
        {CFG["bdf"]} if CFG["bdf"] else set())
    members["interpretation.txt"] = interpretation_txt(
        [(sorted(g[1])[0], g[2]) for g in groups])

    # ---- task 52: shared facts layer (same assembly as full_report) ----
    comps_manifest, missing = [], lost
    facts, facts_err = fr_isolated(report_facts)
    if facts is not None:
        for c in fr_components(facts):
            entry = {k: c[k] for k in ("name", "path", "present",
                                       "bytes", "error")}
            if c["present"] and c["path"] not in members:
                members[c["path"]] = c["data"]
                entry["bytes"] = len(members[c["path"]])
            elif not c["present"]:
                missing.append(entry)
            comps_manifest.append(entry)
    else:
        missing.append({"name": "facts_layer", "path": "*",
                        "present": False, "bytes": 0,
                        "error": f"report_facts failed: {facts_err}"})

    for name in ("console.log", "system.txt"):
        if name in members:
            members[name] = support.mask(
                members[name].decode(errors="replace")).encode()
    if "user-actions.json" in members:      # JSON inside JSON: escaped quotes
        members["user-actions.json"] = re.sub(
            rb'(token\\*"\s*:\s*\\*")[^"\\]+', rb"\1" + b"[hidden]",
            members["user-actions.json"])

    vinfo = version_info()
    if vinfo["git_sha"] is None and vinfo["fingerprint"] != "partial":
        warnings.append("git sha unavailable; match build by fingerprint "
                        "against repo")
    manifest = {
        "tool_git_sha": vinfo["git_sha"],
        "git_sha_source": vinfo["git_sha_source"],
        "tool_version": vinfo["version"],
        "tool_fingerprint": vinfo["fingerprint"],
        "built_at": datetime.now(timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"),
        "host": {"hostname": socket.gethostname(),
                 "kernel": os.uname().release,
                 "python": sys.version.split()[0]},
        "bdfs": sorted(bdfs),
        "current_card": {"bdf": cur_bdf, "serial": cur_serial,
                         "serial_source": cur_src},
        "dumps": [{"path": f"dumps/{rel}/dump.json",
                   "serial": d.get("serial"),
                   "serial_source": d.get("serial_source"),
                   "card": dump_label(d)}
                  for rel, _, d in groups],
        "members": [{"path": p, "bytes": len(b)}
                    for p, b in sorted(members.items())],
        "components": comps_manifest,
        "missing": missing,
        "truncated": truncated,
        "warnings": warnings,
        "note": "contains card serials, the computer name, user names and "
                "system messages; known passwords, wallets and tokens are "
                "masked",
    }
    members["manifest.json"] = json.dumps(manifest, indent=1).encode()

    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for name in sorted(members):
            data = members[name]
            ti = tarfile.TarInfo(f"support/{name}")
            ti.size = len(data)
            ti.mtime = int(time.time())
            tf.addfile(ti, io.BytesIO(data))
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
    return buf.getvalue(), f"ga100-fuse-support-{stamp}.tar.gz"


# ---------------------------------------------------- full unlock report
# ONE facts layer feeds BOTH save-forever products: GET /api/full_report
# (the human+machine zip) and GET /api/support_bundle (the developer
# tar.gz). report_facts() reads the state dir and the read-only APIs
# once; fr_components() renders the shared artifacts; every source runs
# behind fr_isolated() so ONE failing component degrades to a manifest
# entry {present:false, bytes:0, error:reason} — the archives are
# complete or they are a 500, never partial. FR-1 honesty: anything the
# data cannot support says 'not captured', never a silent skip.

FR_TAIL = BUNDLE_TAIL        # per-log tail cap inside the report zip
                             # (byte-identical to the bundle's own tail)
NOT_CAPTURED = "not captured"


def fr_isolated(fn):
    """(value, None) or (None, 'Type: msg') — the component wall."""
    try:
        return fn(), None
    except Exception as e:                       # noqa: BLE001 — boundary
        return None, f"{type(e).__name__}: {e}"


def _fr_state_tail(name, cap):
    """Tail bytes of a state-dir file; absent/unreadable RAISES — the
    caller's fr_isolated() wrapper turns it into a named reason."""
    p = _state_file(name)
    if not os.path.exists(p):
        raise FileNotFoundError(f"{name} not present in state dir")
    return _tail_bytes(p, cap)


def _fr_serial(bdf=None, chip=None):
    """(serial, source) for the card the report describes, in order of
    trust: the live console view (real probe or mock dump), a hardware
    read at the target BDF, the newest archived dump, the newest journal
    entry carrying a serial. Task-129 owner-scope rule (inventory 130
    row 17): an artifact whose OWN chip witness differs from the card's
    chip can never name this card's serial inline — the fallbacks skip
    foreign-chip artifacts; with no live chip and artifacts that disagree
    on WHO the card is, the serial stays 'not captured' inline (those
    artifacts surface, labelled, under 'other cards in this slot').
    Last resort says so out loud."""
    with state_lock:
        s = STATE.get("serial")
    if s:
        return str(s), "live console state"
    tb = _target_bdf(bdf)
    if tb:
        # card_serial answers a (serial, source) TUPLE: unwrap it and
        # accept only a truthy serial, so (None, "unavailable") falls
        # through to the archived-dump and journal sources.
        res, _e = fr_isolated(lambda: card_serial(tb))
        if res and res[0]:
            return str(res[0]), f"card read at {tb} ({res[1]})"

    def _artifact_candidates():
        """[(serial, source, card_kind, card_key)] newest first from the
        archived dumps, then the journal — parsed once, shared by both
        fallback planes."""
        out = []
        dirs, _e2 = fr_isolated(_bundle_dump_dirs)
        for dd in reversed(dirs or []):          # newest first
            try:
                with open(os.path.join(dd, "dump.json")) as f:
                    dj = json.load(f)
            except (OSError, ValueError):
                continue
            if not dj.get("serial"):
                continue
            card = _dump_card_of(dj)
            out.append((str(dj["serial"]),
                        "newest archived dump ("
                        + os.path.relpath(dd, dumps_dir()) + ")",
                        card[0], card[1]))
        try:
            with open(_journal_path()) as f:
                lines = f.readlines()
        except OSError:
            lines = []
        for ln in reversed(lines):
            try:
                ev = json.loads(ln)
            except ValueError:
                continue
            if not isinstance(ev, dict) or not ev.get("serial"):
                continue
            eck = ev.get("chip")
            out.append((str(ev["serial"]), "newest burn journal entry",
                        "chip" if eck else "unattributed", eck))
        return out

    cands = _artifact_candidates()
    if chip:
        # chip-known card: only an artifact whose OWN witness agrees
        # (or carries none — legacy) may name this card's serial
        for ser, src, kind, key in cands:
            if kind != "chip" or key == chip:
                return ser, src
        return None, (NOT_CAPTURED + " — no live card and no "
                      "chip-consistent artifact carries a serial")
    # chip-unknown: one unanimous chip witness among the artifacts may
    # vouch secondarily; disagreeing witnesses name NOTHING inline
    keyed = {key for _s, _r, k, key in cands if k == "chip"}
    if len(keyed) > 1:
        return None, (NOT_CAPTURED + " — no live card read and the "
                      "archived artifacts name different chips (see "
                      "'other cards in this slot')")
    return ((cands[0][0], cands[0][1]) if cands else
            (None, NOT_CAPTURED + " — no live card, no archived dump and "
             "no journal entry carries a serial"))


def _dump_card_of(d):
    """('chip', key) | ('serial', s) | ('unattributed', None) for a parsed
    dump dict (evidence 122 A1 §4). The chip key is computed LAZILY from
    the dump's rows (past dumps carry rows 8-15; no backfill write) and
    wins over the stored serial; a dump with neither is unattributed. The
    old bdf/slot fallback is gone — the slot proves nothing about the
    card."""
    ck = d.get("chip") or chip_key(d.get("rows") or {})
    if ck:
        return ("chip", ck)
    ser = d.get("serial")
    if ser:
        return ("serial", str(ser))
    return ("unattributed", None)


def _fr_serial_dumps(serial, bdf, chip=None):
    """Archived dumps related to the card the report describes, oldest
    first. Membership (evidence 122 A1 §4): a dump belongs when its CHIP
    key equals the live chip (authority) or, secondarily, when its serial
    equals the report serial. A serial-only match whose chip key is
    ABSENT or DIFFERENT is listed in `foreign_suspect` — it can never
    serve as the stock-at-first-sight record. BDF-slot matching without
    serial or chip is no longer accepted at all. Unreadable dump dirs are
    named in `unreadable`, never skipped silently."""
    out, unreadable = [], []
    for dd in _bundle_dump_dirs():               # oldest first
        rel = os.path.relpath(dd, dumps_dir())
        try:
            with open(os.path.join(dd, "dump.json"), "rb") as f:
                raw = f.read()
            d = json.loads(raw)
        except (OSError, ValueError) as e:
            unreadable.append({"dir": rel, "error": str(e)})
            continue
        card = _dump_card_of(d)
        ser = d.get("serial")
        chip_match = bool(chip) and card == ("chip", chip)
        ser_match = bool(serial) and str(ser or "") == str(serial)
        if not (chip_match or ser_match):
            continue
        out.append({"rel": rel, "dir": dd, "dump": d, "raw": raw,
                    "chip": card[1] if card[0] == "chip" else None,
                    "card_kind": card[0], "chip_match": chip_match,
                    # serial matched but the chip key differs or is absent:
                    # suspect re-label / keyless legacy dump, never stock
                    "foreign_suspect": bool(ser_match) and not chip_match})
    return {"dumps": out, "unreadable": unreadable,
            "foreign_suspect": [d["rel"] for d in out
                                if d["foreign_suspect"]]}


def _fr_chip(bdf, serial, dumps):
    """(chip, source) for the card the report describes, in order of
    trust: the live chip-ID read (the die-ID gate's own witness); the
    newest serial-matching archived dump (chip computed lazily from its
    rows — the migration stance: historical dumps are keyed at read
    time, never rewritten); the newest journal event carrying this serial
    and a chip key. None says so out loud."""
    res, _e = fr_isolated(lambda: read_die_id(_target_bdf(bdf)))
    if res:
        ck = chip_key(res)
        if ck:
            return ck, "live chip-ID read (fuse rows 8-15,55-86)"
    for entry in reversed(dumps or []):           # newest first
        if entry.get("chip") and entry.get("card_kind") != "unattributed":
            if serial is None or str(entry["dump"].get("serial") or "") \
                    == str(serial) or entry.get("chip_match"):
                return entry["chip"], ("newest archived dump "
                                       + entry["rel"])
    try:
        with open(_journal_path()) as f:
            lines = f.readlines()
    except OSError:
        lines = []
    for ln in reversed(lines):
        try:
            ev = json.loads(ln)
        except ValueError:
            continue
        if isinstance(ev, dict) and ev.get("chip") and (
                serial is None or str(ev.get("serial") or "") == str(serial)):
            return ev["chip"], "newest burn journal entry"
    return None, (NOT_CAPTURED + " — no live chip-ID read, no chip-keyed "
                  "dump and no chip-keyed journal entry")


def _fr_member_rel(rel):
    """Zip-internal dump path WITHOUT the board serial (download
    privacy): 'sn-<serial>/<stamp>' -> '<stamp>'; other layouts keep a
    flattened form of their own (bdf dirs carry no serial anyway)."""
    parts = rel.split(os.sep)
    if len(parts) >= 2 and parts[0].startswith("sn-"):
        parts = parts[1:]
    elif len(parts) >= 2 and parts[0].startswith("bdf-"):
        parts = parts[1:]
    return "-".join(p.replace(os.sep, "-") for p in parts) or rel


# ---- task-227c: the zip as the DURABLE PROVENANCE AUDIT surface --------
# Doctrine (evidence/227q): every cited external artifact either rides
# the report zip under evidence/ (with an attribution note stating
# exactly what it substantiates) or is NAMED in provenance-gaps.md — a
# cited artifact is never silently omitted. pII rule: hostnames and
# local user paths never ship; board serials are doctrine-OK.

_PII_REPL_HOST = "<host>"
_PII_REPL_HOME = "<home>"


def _fr_pii_scrub_text(s):
    """Strip doctrine-banned identifiers from shipped artifact text
    (227q Q4, 227c2 fix 1): the machine hostname -> '<host>'; ANY local
    user home ('/home/<user>', '/Users/<user>', this process's own
    expanduser('~'), '/root') -> '<home>'. The old hardcoded
    '/home/user' shipped every other username verbatim — the
    doctrine is 'local user paths never ship', not 'one username never
    ships'. Word-bounded so 'HTTP', '/rootfs' and 'localhost' (never a
    personal host id) survive untouched."""
    host = socket.gethostname()
    if host and host not in (_PII_REPL_HOST, "localhost"):
        s = re.sub(r"(?<![0-9A-Za-z_.-])" + re.escape(host)
                   + r"(?![0-9A-Za-z_-])", _PII_REPL_HOST, s)
    home = os.path.expanduser("~")
    if home and home not in ("", "/"):
        s = s.replace(home, _PII_REPL_HOME)
    s = re.sub(r"/home/[^/\s\"']+", _PII_REPL_HOME, s)
    s = re.sub(r"/Users/[^/\s\"']+", _PII_REPL_HOME, s)
    s = re.sub(r"/root(?![0-9A-Za-z_-])", _PII_REPL_HOME, s)
    return s


def _fr_pii_scrub_bytes(raw):
    try:
        s = raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw
    out = _fr_pii_scrub_text(s)
    return raw if out == s else out.encode("utf-8")


# The external artifacts the provenance registry cites by name. Both
# tags render 'tested recipe' on the UI, and NEITHER artifact is part of
# the described card's own dump set — exactly the two chain breaks 227q
# found (Q1.1 bench record, Q1.2 cross-serial readback dump).
_CITED_EVIDENCE = (
    {
        "tag": _FS_BURN,
        "artifact": "rev-65-fresh-dump-20261127-163538.json "
                    "(bench record)",
        "member": "evidence/bench-records/"
                  "rev-65-fresh-dump-20261127-163538.json",
        "candidates": [("state-evidence",
                        "rev-65-fresh-dump-20261127-163538.json"),
                       ("state-evidence",
                        "65-fresh-dump-20261127-163538.json"),
                       ("repo-evidence",
                        "rev-65-fresh-dump-20261127-163538.json"),
                       ("repo-evidence",
                        "65-fresh-dump-20261127-163538.json")],
        "substantiates": (
            "The dated bench dump (started 2026-11-27T16:35:38) in which",
            "the recipe words behind this tag were burned and READ BACK",
            "verified: chain-1 blocks 5,6,7,8,9,11-16,19,20,23,26,27 at",
            "rows 294-309, chain-2 blocks 39/47/49 at rows 310-312",
            "(the task-105 bench note at the _FF_SOURCE definition).",
            "Substantiates: the RECIPE WORDS for the eight features",
            "carrying this tag (sms, vram, pcie, nvlink, mig, nvdec,",
            "nvjpg, ofa). Verification class: bench-record external,",
            "read-back evidence.",
            "Does NOT substantiate: a post-burn functional boot, any",
            "other feature, or attribution of THIS card's own history",
            "(that stays with the burn log and this card's dumps).",
        ),
    },
    {
        "tag": _FS_GPU2,
        "artifact": "sn-1000000000001/20261204-001544 "
                    "(readback dump)",
        "member": "evidence/cited-dumps/20261204-001544/dump.json",
        "candidates": [("store", ("sn-1000000000001", "20261204-001544",
                                  "dump.json")),
                       ("state-evidence",
                        "sn-1000000000001-20261204-001544.dump.json")],
        "substantiates": (
            "Post-burn readback dump of the GPU2 bench card (board",
            "serial 1000000000001): rows 484-487 carry the burned IFF",
            "SS tuple with crc_ok true — the moved-boundary evidence",
            "(bit5 present only at rows 484/486, read from the post",
            "dumps — task-180 HIT-2) behind ss_override's provenance",
            "tag.",
            "Substantiates: the burned words equal the read-back for",
            "ss_override ONLY. Verification class: bench-record",
            "external, read-back evidence.",
            "Does NOT substantiate: a functional boot, or any other",
            "feature of this card. The matching burn-log.jsonl rows",
            "(serial 1000000000001, VERIFY OK) ride this package",
            "verbatim; this file is the dump the tag names.",
        ),
    },
)


def _fr_cited_roots():
    """(state-evidence dir, repo-evidence dir): where a cited bench
    record may live. The repo root resolves from the installed package
    location (host/ga100vfi/console/service.py -> repo root)."""
    repo = os.path.abspath(os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        *([os.pardir] * 3)))
    return (os.path.join(CFG["state_dir"], "evidence"),
            os.path.join(repo, "evidence"))


def _fr_cited_paths(entry):
    """Absolute candidate paths for one cited artifact (search order)."""
    st_ev, repo_ev = _fr_cited_roots()
    out = []
    for kind, rel in entry["candidates"]:
        if kind == "store":
            parts = [rel] if isinstance(rel, str) else list(rel)
            out.append(os.path.join(dumps_dir(), *parts))
        else:
            out.append(os.path.join(st_ev if kind == "state-evidence"
                                    else repo_ev, rel))
    return out


def _fr_find_cited(entry):
    """(path, raw bytes) of the first readable non-empty candidate,
    else None. Read-only; invents nothing."""
    for p in _fr_cited_paths(entry):
        try:
            with open(p, "rb") as f:
                raw = f.read()
        except OSError:
            continue
        if raw.strip():
            return p, raw
    return None


def _fr_evidence_bundle(facts):
    """(zip_members, rows) — the cited external artifacts the report
    package can actually carry. Rows drive evidence/ATTRIBUTION.md and
    provenance-gaps.md. 'Cited' = the provenance registry tags the
    console's sheet/source ladder can display for this card (displayed
    tags, per the readable inventory/stock layers, are marked)."""
    displayed = set()
    for src in (facts.get("inventory"), facts.get("stock_features")):
        for ft in ((src or {}).get("features") or []):
            for s in ft.get("source") or ():
                displayed.add(s)
    members, rows = {}, []
    for entry in _CITED_EVIDENCE:
        row = {"tag": entry["tag"], "artifact": entry["artifact"],
               "member": entry["member"],
               "displayed": entry["tag"] in displayed,
               "substantiates": entry["substantiates"]}
        found = _fr_find_cited(entry)
        if found is None:
            row["status"] = "absent"
            row["searched"] = _fr_cited_paths(entry)
        else:
            path, raw = found
            scrubbed = _fr_pii_scrub_bytes(raw)
            row["status"] = "bundled"
            row["found_path"] = path
            # 227c2 fix 3: the published sha256 is over the FINAL
            # scrubbed bytes the zip actually ships — the integrity
            # anchor must match the file a downloader hashes.
            # (Re-scrubbing scrubbed bytes is a no-op: the replacements
            # '<home>'/'<host>' match none of the patterns.)
            row["sha256"] = hashlib.sha256(scrubbed).hexdigest()
            members[entry["member"]] = scrubbed
        rows.append(row)
    return members, rows


def _fr_evidence_notes(rows, scan_err=None):
    """(ATTRIBUTION.md, provenance-gaps.md) text from the bundle rows.
    Both files ALWAYS ship: the gaps file states 'nothing missing' when
    nothing is missing — silence is never the declaration."""
    attr = ["# Evidence bundled with this report — what each file "
            "substantiates",
            "",
            "The provenance tags in this package cite external artifacts",
            "(a bench record and a cross-serial readback dump). Doctrine",
            "(task-227c, evidence/227q): every cited artifact either rides",
            "this zip under evidence/ or is named in provenance-gaps.md —",
            "never silently omitted. Serials are doctrine-OK inside the",
            "package; zip paths stay serial-free (download privacy).",
            ""]
    gaps = ["# Provenance gaps — cited evidence vs this package",
            "",
            "One line per external artifact the provenance tags cite.",
            "'ABSENT FROM THE STORE' means this console could not bundle",
            "it; the claim behind that tag then rests on the tag text and",
            "the burn-log rows printed in report.md ONLY — declared here,",
            "not hidden.",
            ""]
    if scan_err:
        attr.append(f"NOTE: the evidence scan itself failed — {scan_err}; "
                    "treat every cited artifact as unverified in this "
                    "package.")
        gaps.append(f"NOTE: the evidence scan itself failed — {scan_err}.")
        # 227c2 fix 2: a failed scan proves NOTHING — it must never be
        # followed by the affirmative 'nothing missing' line below.
        gaps.append("Because the scan failed, NOTHING is proven here: "
                    "no cited artifact was bundled and none was "
                    "confirmed absent — every citation in this package "
                    "remains unverified until the scan succeeds.")
        gaps.append("")
    if not rows and not scan_err:
        attr.append("No external artifacts are cited by this build's "
                    "provenance registry.")
        gaps.append("No cited artifacts — nothing missing.")
    for r in rows:
        disp = ("yes" if r["displayed"] else "no — registry-default")
        attr.append(f"- {r['artifact']}")
        attr.append(f"    cited by tag: '{r['tag']}' (displayed on "
                    f"this card's faces: {disp})")
        if r["status"] == "bundled":
            attr.append(f"    bundled at: {r['member']}")
            attr.append(f"    sha256: {r['sha256']}")
            for ln in r["substantiates"]:
                attr.append("    " + ln)
            gaps.append(f"- {r['artifact']}: BUNDLED at {r['member']} "
                        f"(sha256 {r['sha256'][:16]}...)")
        else:
            attr.append("    ABSENT from this console's stores — see "
                        "provenance-gaps.md for the searched locations")
            gaps.append(f"- {r['artifact']}: ABSENT FROM THE STORE "
                        "(searched: " + ", ".join(r.get("searched", ()))
                        + ") — the claim is NOT dropped; this file is "
                        "the declaration")
    return "\n".join(attr) + "\n", "\n".join(gaps) + "\n"


def _fr_journal(serial, bdf, chip=None):
    """Parse burn_journal.jsonl into pass-grouped burn entries — the
    journal ALONE decides the VERIFY verdicts (FR-1: the console reports
    the journal's word, never a client-side re-declaration):
      * 'verified' event                       -> VERIFY OK
      * 'command_may_be_issued' verify:"FAIL"  -> VERIFY FAIL
        (the production encoding of a latched command whose readback
        mismatched — STOP, no retry)
      * a command with NO later verified event for its row ANYWHERE in
        the journal                         -> UNRESOLVED (true
        uncertainty — never 'verified exists but carries another card's
        serial', the dropout bug of evidence 122 A2)

    ATTRIBUTION (evidence 122 A1 §5/A2): every event is keyed
    ('chip',k) | ('serial',s) | ('slot',bdf) — chip primary, serial
    secondary, slot never. Commands resolve by ROW LINEAGE: a 'verified'
    event resolves the OLDEST unresolved same-row command whose card key
    is equal, unknown ('slot') or serial-compatible, and the resolved
    entry ADOPTS the verified event's card; a verified event is never
    dropped for serial disagreement — it re-attributes. Entries whose
    card is not this card are listed under foreign_cards (verbatim, with
    their own VERIFY verdict); keyless legacy row events under
    unattributed_entries — both listed separately, NEVER merged into
    this card's verified history, NEVER silently dropped.
    row/word/old->new/ts/boot_id/pass are carried verbatim; old falls
    back to the paired command's `before`. Events without a row
    (vbios/inforom/console updates) return separately as `other`."""
    try:
        with open(_journal_path()) as f:
            raw = f.read()
    except OSError as e:
        raise OSError(f"burn_journal.jsonl unreadable: {e}") from e

    def _card(ev):
        if ev.get("chip") is not None:
            return ("chip", ev["chip"])
        if ev.get("serial") is not None:
            return ("serial", str(ev["serial"]))
        return ("slot", ev.get("bdf"))

    def _is_current(ccard):
        kind, val = ccard
        if kind == "chip":
            return chip is not None and val == chip
        if kind == "serial":
            # secondary key: a stamped-serial event belongs when the
            # serial matches (chip-era events carry the chip and land
            # in the branch above — the serial dropout of A2 can no
            # longer silently delete them)
            return serial is not None and val == str(serial)
        return False                    # slot-only: NEVER matches a card

    entries, other, unattr = [], [], []
    foreign = {}

    def _mk(cmd, ver, vcard, verify, note):
        src = ver if ver is not None else cmd
        old = None
        if ver is not None:
            old = ver.get("old")
            if old is None:
                old = cmd.get("before") if cmd else None
        word = (ver.get("word") if ver is not None else cmd.get("after"))
        return {"row": src.get("row"), "word": word,
                "old": old,
                "new": (src.get("new") if src.get("new") is not None
                        else word),
                "ts": src.get("ts"), "boot_id": src.get("boot_id"),
                "pass": src.get("pass"), "verify": verify, "note": note,
                "serial": src.get("serial"), "chip": src.get("chip"),
                "card": vcard}

    def _route(e):
        ccard = e.pop("card")
        if _is_current(ccard):
            entries.append(e)
        elif ccard[0] == "slot":
            unattr.append(e)
        else:
            key = f"{ccard[0]}:{ccard[1]}"
            g = foreign.setdefault(key, {
                "card": ccard[0],
                "chip": ccard[1] if ccard[0] == "chip" else None,
                "serial": ccard[1] if ccard[0] == "serial" else None,
                "entries": []})
            if g.get("serial") is None and e.get("serial") is not None:
                g["serial"] = str(e["serial"])
            g["entries"].append(e)

    pending = {}                        # row -> [unresolved commands]
    for ln in raw.splitlines():
        try:
            ev = json.loads(ln)
        except ValueError:
            continue
        if not isinstance(ev, dict):
            continue
        kind = ev.get("event")
        row = ev.get("row")
        if kind == "command_may_be_issued" and row is not None:
            if ev.get("verify") == "FAIL":
                _route(_mk(ev, None, _card(ev), "FAIL",
                           ev.get("note", "readback mismatch")))
            else:
                pending.setdefault(row, []).append(ev)
        elif kind == "verified" and row is not None:
            vcard = _card(ev)
            q = pending.get(row) or []
            cmd = None
            for i, cev in enumerate(q):
                ccard = _card(cev)
                if (ccard == vcard or ccard[0] == "slot"
                        or (vcard[0] != "slot"
                            and (ccard[1] is None
                                 or str(ccard[1]) == str(vcard[1])))):
                    cmd = q.pop(i)      # oldest compatible command wins
                    break
            if not q:
                pending.pop(row, None)
            _route(_mk(cmd, ev, vcard, ev.get("verify") or "OK",
                       ev.get("note")))
        elif kind in ("command_may_be_issued", "verified",
                      "card_stopped") and row is None:
            other.append(ev)
        elif kind not in ("command_may_be_issued", "verified",
                          "card_stopped"):
            other.append(ev)
    unresolved = False
    for row, cmds in pending.items():
        for cmd in cmds:
            unresolved = True
            _route(_mk(cmd, None, _card(cmd), "UNRESOLVED",
                       "command issued, no later verdict for this row "
                       "anywhere in the journal"))
    groups = {}
    for e in entries:
        groups.setdefault((e.get("pass"), e.get("boot_id")), []).append(e)
    passes = [{"pass": p, "boot_id": b, "entries": es}
              for (p, b), es in groups.items()]
    passes.sort(key=lambda g: (g["pass"] is None, g["pass"] or 0,
                               str(g["boot_id"])))
    return {"raw": raw, "entries": entries, "passes": passes,
            "other": other, "uncertain": unresolved,
            "foreign_cards": foreign, "unattributed_entries": unattr,
            "journal_uncertain": journal_uncertain(_journal_path(),
                                                   chip=chip)}


def _fr_devid_names(word):
    """PCIE_DEVIDA/B field names a record word decodes to ([] if none) —
    the honest way to spot an identity burn in the journal."""
    if word is None:
        return []
    try:
        d = ff_decode(int(word))
        return [f["name"] for f in
                ff_field_values(d["chain"], d["block"], d["data"])
                if f["name"].startswith("PCIE_DEVID")]
    except (TypeError, ValueError):
        return []


def _fr_lspci_identity(bdf):
    """Best-effort pure-read identity from lspci for the target slot:
    {device_id, subsystem_id, link} — each None when unreadable."""
    if not bdf:
        return {"device_id": None, "subsystem_id": None, "link": None,
                "error": NOT_CAPTURED + " — no target BDF on this host"}
    slot = bdf.split(":", 1)[1] if bdf.count(":") == 2 else bdf
    out = sh(["lspci", "-nn", "-vv", "-s", slot]) or ""
    res = {"device_id": None, "subsystem_id": None, "link": None,
           "error": None}
    if out.startswith("<<") or not out.strip():
        res["error"] = NOT_CAPTURED + f" — lspci has no stanza for {slot}"
        return res
    m = re.search(r"\[10de:([0-9a-fA-F]{4})\]", out.splitlines()[0])
    if m:
        res["device_id"] = "0x" + m.group(1)
    for ln in out.splitlines():
        if "Subsystem:" in ln:
            sm = re.search(r"\[([0-9a-fA-F]{4}:[0-9a-fA-F]{4})\]", ln)
            res["subsystem_id"] = sm.group(1) if sm else \
                ln.split("Subsystem:", 1)[1].strip()[:80]
        if "LnkCap:" in ln or "LnkSta:" in ln:
            res["link"] = (res["link"] or "") + ln.strip() + "\n"
    if not res["device_id"]:
        res["error"] = NOT_CAPTURED + f" — lspci stanza for {slot} " \
                                      "carries no 10de device id"
    return res


def _fr_update_verdict():
    """The LAST update-check verdict — read from the in-memory cache,
    NEVER a forced fetch (a report must not touch the network)."""
    res = UPDATE["res"]
    if res is None:
        raise LookupError("no update check has run in this console "
                          "session (GET /api/update/check would run one; "
                          "the report never forces the network)")
    return dict(res, age_s=round(time.time() - UPDATE["ts"]))


def _fr_pico_presence():
    """Read-only pico/serial presence: ttyACM/ttyUSB ports on this host
    (the flasher box). serial_ports() globs /dev and reads sysfs only."""
    info = serial_ports()
    ports = info.get("ports") or []
    return {"ttyACM_present": any(
        str(p.get("path", "")).startswith("/dev/ttyACM") for p in ports),
        "pico_present": any(p.get("pico") for p in ports),
        "default": info.get("default"), "ports": ports}


def _mask_foreign_serials(obj, own_serial):
    """task-172 (174 HIT-1, chip-scope): raw bench log tails may name
    OTHER cards' full serials. Any 13-digit token that is not this card's
    own serial is masked to its last four digits (fail-closed: an unknown
    13-digit token counts as foreign). Recurses through the campaign
    dict; every string — including nested log tails — is rewritten."""
    own = str(own_serial) if own_serial else ""

    def sub(m):
        s = m.group(0)
        return s if own and s == own else "*" * 9 + s[-4:]

    def mask(s):
        return re.sub(r"\b\d{13}\b", sub, s)

    if isinstance(obj, str):
        return mask(obj)
    if isinstance(obj, list):
        return [_mask_foreign_serials(x, own_serial) for x in obj]
    if isinstance(obj, dict):
        return {(mask(k) if isinstance(k, str) else k):
                _mask_foreign_serials(v, own_serial)
                for k, v in obj.items()}
    return obj


def _fr_campaign_stats(own_serial=None):
    """Glitch/hunt campaign data persisted in the state dir:
    shot-ledger.json (per-boot attempt ledger), campaign.log tail and a
    goldilocks.jsonl line summary. When NOTHING campaign-shaped exists
    the component is absent with an honest reason (the console never
    invents campaign history). Foreign serials in the tails are masked
    to last-4 (174 HIT-1); the note states it plainly."""
    led = _load_state("shot-ledger.json")
    slog, serr = fr_isolated(
        lambda: _fr_state_tail("campaign.log", 256 << 10))
    gold, gerr = fr_isolated(
        lambda: _fr_state_tail("goldilocks.jsonl", 256 << 10))
    if led is None and slog is None and gold is None:
        raise FileNotFoundError(
            NOT_CAPTURED + " — no campaign artifacts in the state dir "
            "(no shot-ledger.json, no campaign.log, no goldilocks.jsonl;"
            " hunt/campaign stats only exist once a campaign has run)")
    graw = (gold or b"").decode("utf-8", "replace")
    out = {"shot_ledger": led,
           "campaign_log_tail": (slog or b"").decode(
               "utf-8", "replace")[-8000:],
           "campaign_log_error": serr,
           "goldilocks_lines": sum(1 for l in graw.splitlines() if l),
           "goldilocks_tail": graw[-8000:],
           "goldilocks_error": gerr}
    out = _mask_foreign_serials(out, own_serial)
    out["serial_scope_note"] = ("Other cards' serial numbers in these logs "
                                "are masked to their last four digits.")
    return out


def report_facts(bdf=None):
    """THE facts layer — one read of every source the full report and
    the support bundle describe. Every value is a (value, error) pair;
    a failing source never raises out of here. Callers render; they do
    not re-read."""
    bdf = _target_bdf(bdf)
    # live chip witness FIRST (task-129 owner-scope rule): the serial
    # resolution must know which chip is authoritative before any
    # archived artifact gets to name the card inline (130 row 17)
    _lpc, _lpe = fr_isolated(lambda: live_chip(bdf or CFG["bdf"]))
    live_peek = _lpc[0] if _lpc else None
    serial, serial_src = _fr_serial(bdf, chip=live_peek or None)
    f = {"generated_utc": datetime.now(timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"),
         "bdf": bdf, "serial": serial, "serial_source": serial_src}
    f["dumps"], f["dumps_error"] = fr_isolated(
        lambda: _fr_serial_dumps(serial, bdf))
    # chip identity (evidence 122 A1 §4): derive the key, THEN judge dump
    # membership — dumps whose key differs from (or lacks) the live chip
    # are foreign-suspect and can never be the stock record
    chip, chip_src = _fr_chip(bdf, serial, (f["dumps"] or {}).get("dumps"))
    f["chip"], f["chip_source"] = chip, chip_src
    if f["dumps"]:
        for d in f["dumps"]["dumps"]:
            d["chip_match"] = (bool(chip) and d["card_kind"] == "chip"
                               and d["chip"] == chip)
            d["foreign_suspect"] = bool(chip) and not d["chip_match"]
        f["dumps"]["foreign_suspect"] = [
            d["rel"] for d in f["dumps"]["dumps"] if d["foreign_suspect"]]
    f["journal"], f["journal_error"] = fr_isolated(
        lambda: _fr_journal(serial, bdf, chip))
    # stock state: OLDEST CHIP-MATCHED dump = first sight by this console;
    # feature decode through the planner's own inventory layer
    stock = [d for d in (f["dumps"] or {}).get("dumps") or []
             if d["chip_match"]]
    f["stock"] = stock[0] if stock else None
    f["stock_features"], f["stock_features_error"] = fr_isolated(
        lambda: _fr_stock_features(f["stock"], bdf))
    f["live"], f["live_error"] = fr_isolated(live_snapshot)
    f["identity_lspci"], f["identity_lspci_error"] = fr_isolated(
        lambda: _fr_lspci_identity(bdf))
    f["inventory"], f["inventory_error"] = fr_isolated(
        lambda: inventory_api(bdf))
    def _ffl():
        lay = ff_layout(bdf)
        # task-212: the bundle's ff-layout.json must always name the card
        # it describes — burn-zone row numbers mean nothing without the
        # card they were read from (external review 2026-12-12: a layout
        # from a previous card on the same BDF read as a contradiction).
        return {**lay, "serial": serial, "chip": chip,
                "bdf": bdf or CFG["bdf"],
                "captured_utc": f["generated_utc"]}
    f["ff_layout"], f["ff_layout_error"] = fr_isolated(_ffl)
    f["hbm"], f["hbm_error"] = fr_isolated(lambda: hbm_probe.hbm_info(bdf))
    f["nvflash"], f["nvflash_error"] = fr_isolated(nvflash_info)
    f["driver"], f["driver_error"] = fr_isolated(driver_state)
    f["update"], f["update_error"] = fr_isolated(_fr_update_verdict)
    f["actions"], f["actions_error"] = fr_isolated(user_actions_api)
    f["pico"], f["pico_error"] = fr_isolated(_fr_pico_presence)
    f["campaign"], f["campaign_error"] = fr_isolated(
        lambda: _fr_campaign_stats(serial))
    f["console_log"], f["console_log_error"] = fr_isolated(
        lambda: _fr_state_tail("console.log", FR_TAIL))
    lp, lp_err = fr_isolated(lambda: _require_state_json("last-preview.json"))
    f["last_preview"], f["last_preview_error"] = lp, lp_err
    # preview validity (evidence 122 A4): the stored preview is only a
    # verdict for THIS chip while chip+plan+age hold — 'present' alone
    # never means SAFE TO BURN anymore
    f["last_preview_validity"] = None
    if lp is not None:
        res, err = fr_isolated(lambda: preview_validity(lp, chip, serial))
        f["last_preview_validity"] = (
            {"valid": res[0], "reason": res[1]} if res is not None
            else {"valid": False, "reason": f"unverifiable — {err}"})
    return f


def _require_state_json(name):
    v = _load_state(name)
    if v is None:
        raise FileNotFoundError(f"{name} not captured (missing or "
                                "unreadable in the state dir)")
    return v


def _fr_stock_features(stock_dump, bdf):
    """Decode a stock dump through the planner's OWN inventory layer —
    the same _inventory_payload that feeds /api/inventory, so the report
    table and the live picker can never drift. `stock_dump` is a
    {rel, dump} entry from _fr_serial_dumps."""
    if not stock_dump:
        raise FileNotFoundError(
            NOT_CAPTURED + " — no archived dump for this serial; the "
            "stock-at-first-sight picture does not exist in this state dir")
    try:
        from . import ga100_ff as ff
    except ImportError:
        import ga100_ff as ff
    d = stock_dump["dump"]
    snap, err = _ff_snapshot_from_rows(ff, d.get("rows") or {},
                                       d.get("bdf") or bdf,
                                       boot_id="stock:" + stock_dump["rel"])
    if snap is None:
        raise ValueError(f"stock dump not decodable by the planner: {err}")
    return _inventory_payload(ff, snap, d.get("bdf") or bdf)


def fr_components(facts):
    """Render the SHARED artifacts from facts — the single assembly both
    /api/full_report and support_bundle pack. Each item:
    {name, path, present, bytes, error, data}; data rides in the dict for
    the packers, the manifest shape is the {name,path,present,bytes,error}
    subset. Pure serialization: nothing here re-reads a source."""
    comps = []

    def add(name, path, value, error, as_json=False):
        if value is not None and as_json and \
                not isinstance(value, (bytes, bytearray)):
            value = json.dumps(value, indent=1, default=str,
                               sort_keys=True).encode()
        # task-227c fix 4: scrub pII at the ONE mapping point every
        # shipped component passes through (burn-log prose, console.log
        # tails, recorded error strings). The on-disk state keeps the
        # raw bytes; the PACKAGE ships the scrubbed copy (227q Q4).
        if isinstance(value, (bytes, bytearray)):
            value = _fr_pii_scrub_bytes(bytes(value))
        elif isinstance(value, str):
            value = _fr_pii_scrub_text(value).encode()
        if error:
            error = _fr_pii_scrub_text(str(error))
        comps.append({"name": name, "path": path, "data": value,
                      "present": value is not None,
                      "bytes": len(value) if value is not None else 0,
                      "error": error})

    jr = facts.get("journal")
    # task-172e: the BUNDLED artifact is named 'burn-log.jsonl' — the
    # banned token must not reach the default-visible file inventory of
    # /api/full_report. The on-disk state file keeps its historical name
    # (burn_journal.jsonl, _journal_path); this add() is the mapping.
    add("burn_log", "burn-log.jsonl",
        jr["raw"].encode() if jr else None,
        facts.get("journal_error"))
    add("fuse_rows", "fuse-rows.txt",
        *fr_isolated(lambda: fuse_rows_text(facts)))
    add("console_log", "console.log", facts.get("console_log"),
        facts.get("console_log_error"))
    add("last_preview", "last-preview.json", facts.get("last_preview"),
        facts.get("last_preview_error"), as_json=True)
    add("inventory_live", "inventory-live.json", facts.get("inventory"),
        facts.get("inventory_error"), as_json=True)
    add("ff_layout", "ff-layout.json", facts.get("ff_layout"),
        facts.get("ff_layout_error"), as_json=True)
    add("version", "version.json", version_info(), None, as_json=True)
    add("update_check", "update-check.json", facts.get("update"),
        facts.get("update_error"), as_json=True)
    add("user_actions", "user-actions.json", facts.get("actions"),
        facts.get("actions_error"), as_json=True)
    add("hbm_info", "hbm-info.json", facts.get("hbm"),
        facts.get("hbm_error"), as_json=True)
    add("pico_serial", "pico-serial.json", facts.get("pico"),
        facts.get("pico_error"), as_json=True)
    add("campaign_stats", "campaign-stats.json", facts.get("campaign"),
        facts.get("campaign_error"), as_json=True)
    return comps


def _burned_rows(facts):
    """{row: (word, time, old)} of this card's confirmed burns. A row written
    in two steps keeps its last word and the word from before the first."""
    out = {}
    for e in ((facts.get("journal") or {}).get("entries") or []):
        word = e.get("word") if e.get("word") is not None else e.get("new")
        if e.get("verify") != "OK" or word is None:
            continue
        was = out.get(int(e["row"]))
        out[int(e["row"])] = (int(word), e.get("ts"),
                              was[2] if was else e.get("old"))
    return out


def fuse_rows_text(facts):
    """All 512 fuse rows of the card as text: first scan, last scan, burn
    log, and what each row does."""
    mine = [d for d in (facts.get("dumps") or {}).get("dumps") or []
            if d.get("chip_match")]
    stock, burned = facts.get("stock"), _burned_rows(facts)
    if not (mine or stock or burned):
        raise ValueError("no saved scan and no burn of this card")
    first = stock or (mine[0] if mine else None)
    last = mine[-1] if mine else first
    L = ["All 512 fuse rows of this card",
         f"Card: {facts.get('serial') or NOT_CAPTURED}"]
    for name, d in (("First scan", first), ("Last scan", last)):
        words = rowinfo.dump_words(d["dump"]) if d else {}
        L.append(f"{name}: " + (f"{d['rel']}, {d['dump'].get('started')}, "
                                f"{len(words)} rows" if d else "none"))
    L.append(f"Burned rows: {len(burned)}")
    if any(d and len(rowinfo.dump_words(d["dump"])) < 512
           for d in (first, last)):
        L.append('"not read": the scan was made before the console saved all '
                 "512 rows. Run a new full dump with the driver unloaded.")
    groups = rowinfo.by_feature(rowinfo.describe(
        {r: b[0] for r, b in burned.items()},
        {r: b[2] for r, b in burned.items() if b[2] is not None}))
    if groups:
        L += ["", "What was burned"] + [f"  {t}: {rows}"
                                        for t, rows in groups]
    return "\n".join(L + [""] + rowinfo.table(
        rowinfo.dump_words(first["dump"]) if first else {},
        rowinfo.dump_words(last["dump"]) if last else {}, burned)) + "\n"


def _comp_manifest(comps):
    return [{k: c[k] for k in ("name", "path", "present", "bytes",
                               "error")} for c in comps]


def _hx(v):
    return f"0x{int(v):08X}" if v is not None else "?"


# the FPF raw rows (non-FF, single-write) the console burns (evidence 122
# A3(c)): their stock hex is legitimately non-zero/non-FF before any burn
FPF_RAW_ROWS = frozenset({2, 3, 6, 7, 48, 49})


def _stock_hex_annotations(rows, entries):
    """{'<row>': [annotations]} for the stock hex appendix (evidence 122
    A3(c)): burned rows carry '← burned (row n, stock -> now, verify)',
    FPF raw rows carry '[FPF raw row — single-write]'. Same helper feeds
    report.md and report.json so they can never drift."""
    burned = {}
    for e in entries or []:
        if e.get("row") is not None:
            burned.setdefault(int(e["row"]), []).append(e)
    out = {}
    for k in (rows or {}):
        try:
            n = int(k)
        except (TypeError, ValueError):
            continue
        ann = []
        try:
            stock_w = int(rows[k], 0) if isinstance(rows[k], str) \
                else int(rows[k])
        except (TypeError, ValueError):
            stock_w = None
        for e in burned.get(n, []):
            ann.append(f"← burned (row {n}, {_hx(stock_w)} -> "
                       f"{_hx(e.get('new'))}, {e['verify']})")
        if n in FPF_RAW_ROWS:
            ann.append("[FPF raw row — single-write]")
        if ann:
            out[str(n)] = ann
    return out


_B27_PROVENANCE_MD = (
    "chain 1 block 27 (bits 432-447) — carries reconfig5/reconfig6 "
    "(ga100_ff.py:148-149). This card's queued record clears exactly ONE "
    "bit: global 432 = reconfig5 bit 0 = GPC5 TPC0 — grounded in the "
    # task-161 re-quote: the inventory note this provenance was grounded in
    # is plain at source now (152 HIT-1 restore); same card, same values.
    "inventory note 'Extra fuse locks still to release: core-group 3 keeps "
    "core-pair (TPC) 0 switched off; core-group 5 keeps core-pair (TPC) 0 "
    "switched off (2 cores per core-pair).' with TPC_DEFECTIVE_GPC5=0x0 "
    "(GPC5 is defect-free on this "
    "card); ~2 SM gain (one TPC, 2 SM per TPC, sm_count ga100_ff.py:581). "
    "Still NOT in the ALLSPARK reference stream and the word's field "
    "meaning is undocumented (task-114b): the 121 audit's "
    "drop-to-expert-opt-in ('reconfig-b27') is DEFERRED pending the "
    "owner's word (unimplemented at e856294 — inventory sets reconfig "
    "targets unconditionally, ga100_ff.py:575), so the row stays queued "
    "carrying this record instead of the old disclaimer; any cleared bit "
    "is boot-replay of this block's LAST record (OTP bits stay burned)")
# task-129c: the p70b B27 leg pins that the ROW-level impact copy is
# ALSO findable verbatim in the report, byte-identical to the sheet's
# ch1b27 'impact' field (same deliberate-literal duplication doctrine
# as the name above — sheet and report must say the same words).
_B27_IMPACT_MD = ("GPC5 TPC0 reconfig, +~2 SM (one TPC, 2 SM per TPC, "
                  "sm_count ga100_ff.py:581) — defect readout "
                  "TPC_DEFECTIVE_GPC5=0 (derived from this card's live "
                  "defect words).")

_BUFFER_MD = (
    "written from the first blank row after the last boot FF, which on a "
    "card with reserved headroom means the after-boot-FF BUFFER rows "
    "themselves: the buffer is headroom for the legacy global-zone rule, "
    "not a hardware limit. Every row here is blank, sits after its own "
    "(chain,block) last record, and is below this card's IFF terminator "
    "(see the floor line). The demo-card 303 floor describes that one "
    "card's boundary, not a universal one.")


def _rr_warn(W, ln):
    """One line per warning (task-129 concision rule): a warning line is
    the first bullet of a note pair (starts '**') or a JOURNAL UNCERTAIN
    block; repeats of the SAME caveat text never print twice."""
    key = re.sub(r"\s+", " ", str(ln)).strip().strip("*").strip()
    if key.startswith(("**", "JOURNAL UNCERTAIN")) or "UNCERTAIN" in key:
        if key in W:
            return []
        W.add(key)
    return [ln]


def _rr_details(summary, lines):
    """Collapse one explanation section one click deeper — the content
    survives verbatim inside the block, only its visibility changes."""
    return ([f"<details><summary>{summary}</summary>", ""]
            + list(lines) + ["", "</details>", ""])


def _rr_feature_details(rows, jrn, W):
    """Per-block explanation sections titled with the block/word they
    explain (task-129 target structure item 3): every burned block gets
    its own collapsed section carrying the block's journal rows plus the
    word name from the feature-sheet rowfacts table."""
    entries = (jrn or {}).get("entries") or []
    by_row = {}
    for e in entries:
        by_row.setdefault(int(e["row"]), []).append(e)
    out = []
    for r in rows or []:
        try:
            word = int(r["after"])
            block = (word >> 6) & 0x3FF
            chain = word & 0x1F
        except (KeyError, TypeError, ValueError):
            continue
        if chain == 0 or chain == 31:
            continue
        ents = by_row.get(int(r.get("row", -1))) or []
        name = dec = None
        # the feature-sheet rowfacts table (service._FS_ROWS) is the ONE
        # source of the per-word name — never a second copy
        rowfact = _FS_ROWS.get("sms") or {}
        key = f"ch{chain}b{block}"
        nm = (rowfact.get(key) or {}).get("name")
        if nm:
            name = " ".join(str(nm).split())
        if name is None:
            name = f"chain {chain} block {block}"
        head = (f"block {block} (chain {chain}) — row "
                f"{r.get('row')}: {word & 0xFFFFFFFF:#010x}")
        body = []
        for e in ents:
            body.append(f"- row {e['row']} {_hx(e.get('old'))} -> "
                        f"{_hx(e.get('new'))} ({e.get('ts')}): "
                        f"VERIFY {e['verify']}")
        if name:
            body.append(f"- word meaning: {name}")
        out += _rr_details(head, body) if body else []
    return out


def _rr_original(facts, W):
    """Permanent original identity section (evidence 122 A3(a)): even
    after a DEVID burn this states the PERMANENT factory identity — CMP
    170HX at 10de:20c2 — never the mutated id."""
    L = ["## Original identity (permanent, factory)"]
    _dev = (facts.get("stock") or {}).get("dump", {}).get("device") \
        if facts.get("stock") else None
    _dev = str(_dev or "0x20c2").lower()
    if _dev.startswith("0x"):
        _dev = _dev[2:]
    L.append(f"- NVIDIA CMP 170HX — device 10de:{_dev}, board serial "
             f"{facts['serial'] or NOT_CAPTURED}, chip key "
             f"{facts.get('chip') or NOT_CAPTURED}")
    L.append(f"  (chip key source: {facts.get('chip_source') or NOT_CAPTURED}"
             " — the chip key is the unwritable fuse-row identity; the"
             " InfoROM serial is secondary)")
    return L


def _rr_card(facts, W):
    """Card identity detail section — every before/after identity line"""
    ser = facts["serial"]
    L = ["## Card identity"]
    if ser:
        L.append(f"- serial: **{ser}** (source: {facts['serial_source']})")
    else:
        L.append(f"- serial: **{NOT_CAPTURED}** — {facts['serial_source']}")
    L.append(f"- target BDF: {facts['bdf'] or NOT_CAPTURED}")
    stock = facts.get("stock")
    before = stock["dump"].get("device") if stock else None
    before_src = (f"stock dump {stock['rel']} (captured "
                  f"{stock['dump'].get('started')})"
                  if stock else f"{NOT_CAPTURED} — no stock dump archived")
    live = facts.get("live") or {}
    lsp = facts.get("identity_lspci") or {}
    after = None
    after_src = None
    if isinstance(live, dict) and live.get("device"):
        after, after_src = live["device"], "live console state"
    elif lsp.get("device_id"):
        after, after_src = lsp["device_id"], f"lspci at {facts['bdf']}"
    L.append(f"- device id BEFORE (stock): {before or NOT_CAPTURED} — "
             f"source: {before_src}")
    L.append(f"- device id AFTER (now): "
             f"{after or (NOT_CAPTURED + ' — no live card readable now')} "
             + (f" — source: {after_src}" if after_src else ""))
    if before and after and str(before) != str(after):
        L += _rr_warn(W, f"- **device id changed**: {before} -> {after}")
    jrn = facts.get("journal") or {}
    devid_rows = []
    for e in jrn.get("entries", []):
        names = _fr_devid_names(e.get("word") if e["verify"] != "FAIL"
                                else e.get("new"))
        for n in names:
            devid_rows.append(f"{n} at row {e['row']} "
                              f"({_hx(e.get('old'))} -> {_hx(e.get('new'))}, "
                              f"{e['ts']}, VERIFY {e['verify']})")
    if devid_rows:
        L.append("- journal shows DEVID change: " + "; ".join(devid_rows))
    else:
        L.append("- journal shows DEVID change: none recorded "
                 "(no PCIE_DEVIDA/PCIE_DEVIDB record burned)")
    if lsp.get("subsystem_id"):
        L.append(f"- subsystem ids (lspci): {lsp['subsystem_id']}")
    else:
        sub_err = lsp.get("error") or \
            "not captured — lspci printed no Subsystem line"
        L.append(f"- subsystem ids (lspci): {sub_err}")
    link = (lsp.get("link") or "").strip()
    if link:
        L.append("- PCIe link:")
        L.extend("  " + l for l in link.splitlines())
    else:
        L.append(f"- PCIe link: {NOT_CAPTURED} — lspci link lines "
                 "unreadable here")
    nv = facts.get("nvflash") or {}
    L.append(f"- firmware/VBIOS version: "
             f"{(live.get('nvidia_smi') or '').strip().splitlines()[0][:120] if isinstance(live, dict) and live.get('nvidia_smi') else NOT_CAPTURED + ' — nvidia-smi not readable (driver unbound or no card)'}")
    L.append(f"- nvflash: {nv.get('path') or NOT_CAPTURED}"
             + (f" (version: {nv['version']})" if nv.get("version")
                else (" (mock mode — version not queried)"
                      if nv.get("mock") else "")))
    L.append(f"- PLM version: {NOT_CAPTURED} — the console reads PLM "
             "fuses, not a versioned PLM image; no PLM version field "
             "exists in any captured artifact")
    return L


def _rr_stock(facts, W):
    """Stock state (at first sight) detail section — feature decode and
    the raw stock row hex appendix (appendix stays UNABRIDGED inside
    its own details block)."""
    stock = facts.get("stock")
    jrn = facts.get("journal") or {}
    L = ["## Stock state (at first sight by this console)"]
    _sus = (facts.get("dumps") or {}).get("foreign_suspect") or []
    if _sus:
        L += _rr_warn(W, f"- **suspected-foreign dumps excluded from "
                         f"stock** (serial matches, chip key differs or "
                         f"absent — never accepted as this card's "
                         f"stock): "
                         + ", ".join(f"`{r}`" for r in _sus))
    if stock:
        L.append(f"Source: the OLDEST CHIP-ID-MATCHED archived dump — "
                 f"`{stock['rel']}` (captured {stock['dump'].get('started')}). "
                 "Decoded through the planner's own inventory layer "
                 "(the same decode as GET /api/inventory).")
        sf = facts.get("stock_features")
        feat_rows, hex_block = [], []
        if sf:
            feat_rows = ["", "| feature | label | status at stock | summary |",
                         "|---|---|---|---|"]
            for ft in sf.get("features", []):
                feat_rows.append(f"| {ft['name']} | {ft['label']} | "
                                 f"{ft['status']} | {ft['summary']} |")
        else:
            feat_rows = [f"- feature decode: {NOT_CAPTURED} — "
                         f"{facts.get('stock_features_error')}"]
        hex_block = ["### Raw row hex (stock appendix)", "```"]
        rows = rowinfo.dump_words(stock["dump"])
        _ann = _stock_hex_annotations(rows, jrn.get("entries"))
        for k in range(512) if rows else ():
            line = f"row {k:3d}: " + (f"0x{rows[k]:08X}" if k in rows
                                      else "not read by this scan")
            for a in _ann.get(str(k), []):
                line += f"  {a}"
            hex_block.append(line)
        if not any(w not in (0, 0xFFFFFFFF) for w in rows.values()):
            hex_block.append(f"(no non-blank rows in the stock dump — or "
                             f"rows dict {NOT_CAPTURED})")
        hex_block.append("```")
        return L, feat_rows, hex_block
    L.append(f"**{NOT_CAPTURED}** — no dump archived for this serial "
             "in this state dir; the stock-at-first-sight picture "
             "does not exist here (never invented).")
    return L, [], []


def _rr_burn(facts, W):
    """THE UNABRIDGED BURN DATA: every journal row burn, grouped by pass,
    row -> block (the 'word' column is the burned word; the block rides
    in the hex annotation) -> word. NEVER compressed (task-129 rule 2).
    Returns (table_lines, collapsed_other_lines)."""
    jrn = facts.get("journal") or {}
    T = []
    if facts.get("journal_error"):
        T.append(f"**{NOT_CAPTURED}** — {facts['journal_error']}")
        return T, []
    if not jrn.get("entries"):
        # task-172 (174 HIT-2): 'journal' is a banned word in the
        # default-visible report body — plain 'burn log'.
        T.append("The burn log holds no row burns for this card yet.")
    burned = _burned_rows(facts)
    info = rowinfo.describe(
        {r: b[0] for r, b in burned.items()},
        {r: b[2] for r, b in burned.items() if b[2] is not None})
    groups = rowinfo.by_feature(info)
    if groups:
        T += ["What was burned, by feature:", ""] + [
            f"- **{t}**: {rows}" for t, rows in groups] + [
            "", "All 512 rows are listed in `fuse-rows.txt`."]
    for g in jrn.get("passes", []):
        p = "PASS ?" if g["pass"] is None else f"PASS {g['pass']}"
        bid = g["boot_id"] or NOT_CAPTURED
        T.append(f"\n### {p} — boot id: {bid}")
        T.append("| row | word | old -> new | time | boot id | VERIFY | "
                 "what it does |")
        T.append("|---:|---|---|---|---|---|---|")
        for e in g["entries"]:
            T.append(f"| {e['row']} | {_hx(e.get('word'))} | "
                     f"{_hx(e.get('old'))} -> {_hx(e.get('new'))} | "
                     f"{e.get('ts') or '?'} | {e.get('boot_id') or '-'} | "
                     f"VERIFY {e['verify']} | " + (
                         (info.get(int(e["row"])) or {}).get("text", "-")
                         if e["verify"] == "OK" else "-") + " |")
            if e.get("note"):
                T.append(f"\n> row {e['row']} note: {e['note']}")
    O = []
    if jrn.get("entries") is not None or not facts.get("journal_error"):
        O.append("## Receipt links")
        O.append("Receipt links (re-verify server-side, read-only): "
                 "GET /api/burn/history (the verified records this "
                 "console trusts), GET /api/dumps + "
                 "GET /api/dumps/get?dir=<dir> (the dump evidence), and "
                 "the burn log copy bundled in this zip.")
    if jrn.get("journal_uncertain"):
        O += _rr_warn(W, "**JOURNAL UNCERTAIN**: the journal's last "
                         "unresolved event is a command_may_be_issued — a "
                         "write may have latched without a readback. "
                         "Treat the last row as UNRESOLVED until re-read "
                         "from the card.")
    return T, O


def _rr_identity(facts, W):
    """Task 148: the 'Technical identity & build data' drawer — every
    technical line the old human header printed (generated-by/build
    line, chip key + key source + serial source + BDF, journal counts,
    the card's boot ids, console git sha + sha source + fingerprint,
    the 'everything below' meta prose) MOVED here verbatim-class for
    class; nothing deleted, only relocated one click deeper so the
    first screen stays six plain lines."""
    jrn = facts.get("journal") or {}
    entries = jrn.get("entries") or []
    L = ["## Technical identity & build data",
         f"Built {facts['generated_utc']} by the GA100 fuse console "
         "(this file is the save-forever record — keep it).",
         f"- card: CMP 170HX — serial {facts['serial'] or NOT_CAPTURED}"
         f" (source: {facts['serial_source']}), chip key "
         f"{facts.get('chip') or NOT_CAPTURED} (source: "
         f"{facts.get('chip_source') or NOT_CAPTURED}), BDF "
         f"{facts['bdf'] or NOT_CAPTURED}"]
    if entries:
        L.append(f"- journal row burns: {len(entries)} row(s), "
                 f"minimum burned row "
                 f"{min(int(e['row']) for e in entries)}")
    else:
        L.append("- journal row burns: none recorded for this card")
    _bids = sorted({str(e.get("boot_id")) for e in entries
                    if e.get("boot_id")})
    L.append("- boot ids in this card's journal: "
             + (", ".join(_bids) if _bids else NOT_CAPTURED))
    if facts.get("journal_error"):
        L.append(f"- journal read error: {facts['journal_error']}")
    try:
        vi = version_info()
        _sha_src = vi["git_sha_source"] or (
            "none — build pinned by fingerprint " + str(vi["fingerprint"]))
        L.append(f"- console git sha: {vi['git_sha'] or NOT_CAPTURED} "
                 f"(source: {_sha_src}); version {vi['version']}, "
                 f"fingerprint {vi['fingerprint']}")
    except Exception:
        L.append("- console build: not captured")
    L.append("- everything below: the UNABRIDGED journal table, then "
             "collapsed detail sections (identity prose, per-block "
             "explanations, provenance, buffer story, environment, "
             "troubleshooting)")
    return L


def _rr_other_cards(facts, W):
    """Foreign-card journal events + keyless legacy events + non-row
    events — each collapsed under a title NAMING the card/event."""
    jrn = facts.get("journal") or {}
    out = []
    _fc = jrn.get("foreign_cards") or {}
    if _fc:
        for _key, g in sorted(_fc.items()):
            _lab = (f"serial {g['serial']}" if g.get("serial")
                    else f"chip {g.get('chip')}")
            if g.get("chip") and g.get("serial"):
                _lab += f" / chip {g['chip']}"
            _rows = ", ".join(str(e["row"]) for e in g["entries"])
            body = ["## Burns recorded for other cards",
                    "(chip-ID/serial attribution, evidence 122 A1 §5 — "
                    "these entries are TRUE for the cards named, listed "
                    "for completeness, NEVER merged into this card's "
                    "history above)", "",
                    f"### Card {_lab} — {len(g['entries'])} entries"
                    f" (rows: {_rows})"]
            for e in g["entries"]:
                body.append(f"- row {e['row']} {_hx(e.get('old'))} -> "
                            f"{_hx(e.get('new'))} ({e.get('ts')}): "
                            f"VERIFY {e['verify']}")
            out += _rr_details(f"Other cards in this slot: {_lab} "
                               f"(journal entries — never merged)", body)
    _ua = jrn.get("unattributed_entries") or []
    if _ua:
        body = ["## Burns without a card identity",
                f"{len(_ua)} legacy row events from before chip-ID "
                "stamping — listed separately; they are NOT part of any "
                "card's verified history and never merged into the "
                "tables above."]
        for e in _ua:
            body.append(f"- {e.get('ts') or '?'}: row {e['row']} "
                        f"{_hx(e.get('old'))} -> {_hx(e.get('new'))} "
                        f"— VERIFY {e['verify']}")
        out += _rr_details(
            f"Unattributed journal events (legacy, no chip key): "
            f"{len(_ua)} — other cards in this slot", body)
    for ev in jrn.get("other") or []:
        body = [f"- {ev.get('event')} {ev.get('ts')} "
                + json.dumps({k: v for k, v in ev.items()
                              if k not in ("event", "ts")},
                             default=str)[:160]]
        out += _rr_details(f"Other journal event: {ev.get('event')} "
                           f"({ev.get('ts')})", body)
    return out


def _rr_env(facts, W):
    """Environment + package artifact list sections."""
    L = ["## Environment"]
    vi = version_info()
    _sha_src = vi["git_sha_source"] or (
        "none — build pinned by fingerprint " + str(vi["fingerprint"]))
    L.append(f"- console git sha: {vi['git_sha'] or NOT_CAPTURED} "
             f"(source: {_sha_src})")
    L.append(f"- console version: {vi['version']}, fingerprint "
             f"{vi['fingerprint']}")
    L.append(f"- python: {sys.version.split()[0]}, platform: "
             f"{sys.platform}, host: {socket.gethostname()}, kernel: "
             f"{os.uname().release}")
    drv = facts.get("driver") or {}
    L.append("- driver state: " + (json.dumps(
        {k: drv.get(k) for k in ("bdf", "bound", "loaded", "version",
                                 "blacklist_active")}, default=str)
        if facts.get("driver") else
        f"{NOT_CAPTURED} — {facts.get('driver_error')}"))
    upd = facts.get("update")
    L.append("- update check (cached verdict, no network at report time): "
             + (json.dumps(upd, default=str) if upd else
                f"{NOT_CAPTURED} — {facts.get('update_error')}"))
    cam = facts.get("campaign")
    if cam:
        L.append(f"- campaign stats: shot-ledger "
                 f"{'present' if cam.get('shot_ledger') else NOT_CAPTURED}, "
                 f"goldilocks lines {cam.get('goldilocks_lines')}, "
                 "campaign log tail included in campaign-stats.json")
    else:
        L.append(f"- campaign stats: {facts.get('campaign_error')}")
    A = []
    comps = facts.get("_comps")
    if comps:
        A.append("## Artifacts in this package")
        for c in comps:
            if c["path"] == "last-preview.json" and c["present"]:
                # a stored preview vouches for a burn only for ITS chip,
                # with a valid plan hash and inside the age window
                lp = facts.get("last_preview") or {}
                v = facts.get("last_preview_validity") or {}
                if v.get("valid"):
                    A.append(f"- last-preview.json: present — "
                             f"{lp.get('verdict') or 'no verdict'} "
                             f"({str(lp.get('ts'))[:10]}, VALID for this "
                             "chip — the stored verdict stands)")
                else:
                    # task-227c fix 5 (227q Q3.2): the stored verdict
                    # may NEVER headline the line that disclaims it —
                    # one honest sentence; no 'SAFE TO BURN' string
                    # co-existing with a stale/foreign qualifier.
                    A.append(f"- last-preview.json: present, but it is "
                             f"NOT a verdict for this card — the stored "
                             f"preview ({str(lp.get('ts'))[:10]}) is "
                             f"stale/foreign: "
                             f"{v.get('reason') or 'unverified'}; re-run "
                             "the preview before trusting any verdict "
                             "from it")
                continue
            A.append(f"- {c['path']}: "
                     + ("present" if c["present"] else
                        f"not captured — {c['error']}"))
        # task-227c fix 1: the evidence bundle is part of the artifact
        # inventory — bundled or named-absent, never silent.
        for r in facts.get("_evidence") or []:
            if r.get("status") == "bundled":
                A.append(f"- {r['member']}: bundled — substantiates the "
                         f"provenance tag '{r['tag']}' (exactly what, "
                         "and what it does NOT prove, is spelled out in "
                         "evidence/ATTRIBUTION.md)")
            else:
                A.append(f"- {r['artifact']}: ABSENT from the store — "
                         "named in provenance-gaps.md with every "
                         "searched location; the claim it backs is NOT "
                         "silently omitted")
        A.append("- provenance-gaps.md: present always — the cited-"
                 "artifact audit trail for this package")
    return L, A


def _rr_trouble(facts):
    """Troubleshooting notes (how to re-verify every claim)."""
    stock = facts.get("stock")
    L = ["## Troubleshooting notes (how to re-verify every claim)"]
    dsf = ("GET /api/dumps then GET /api/dumps/get?dir=" +
           (stock["rel"] if stock else "<dir>") +
           " — the stock rows behind the feature table"
           if stock else "no dump file to re-verify against (stock "
           + NOT_CAPTURED + ")")
    L.append("- Re-verify the STOCK table: " + dsf +
             ". In this zip: dumps/<stamp>/dump.json (serial stripped from "
             "the path for download privacy).")
    L.append("- Re-verify every BURN: GET /api/burn/history — only "
             "read-back-verified rows appear there; a VERIFY FAIL / "
             "UNRESOLVED entry lives in the burn log "
             "(burn-log.jsonl in this zip) exactly as printed above.")
    L.append("- Re-read the feature inventory LIVE: GET /api/inventory"
             + (f"?bdf={facts['bdf']}" if facts["bdf"] else "") +
             " — compare with inventory-live.json in this zip.")
    L.append("- Re-read the FF burn-zone layout: GET /api/ff/layout "
             "(ff-layout.json here).")
    L.append("- HBM topology (read-only): GET /api/hbm (hbm-info.json "
             "here; an error there is recorded, not hidden).")
    L.append("- Identity/link: GET /api/gpu"
             + (f"?bdf={facts['bdf']}" if facts["bdf"] else "") +
             " and GET /api/dmesg.")
    L.append("- Driver/blacklist state: GET /api/driver. Console "
             "provenance: GET /api/live (version block) and "
             "GET /api/update/check (cached).")
    # task-227c fix 1/2: the durable audit surface lives IN the package.
    L.append("- Provenance audit: evidence/ATTRIBUTION.md states exactly "
             "what each bundled artifact substantiates (and what it does "
             "NOT); provenance-gaps.md names every cited artifact the "
             "store could not supply. The 'Methodology' section defines "
             "the verification classes, the batch2 union rule and the "
             "source ladder so every tooltip claim resolves offline.")
    L.append("- Everything above answers over HTTP on this console; the "
             "same facts re-pack any time: GET /api/full_report (this "
             "manifest) and GET /api/full_report/zip.")
    return L


# task-227c fix 2/3 (227q rows Q1.3, Q2, Q3.4): the zip must resolve its
# own claims offline — verification classes, the batch2 union rule, the
# zero-record semantics and the human<->machine source ladder, rendered
# from the SAME rule data the planner enforces (MASTER_ZERO_RECORD_BLOCKS
# / MASTER_ZERO_PROVENANCE) so report and plan can never drift.
def _rr_method():
    zero = ", ".join(str(b) for b in MASTER_ZERO_RECORD_BLOCKS)
    return [
        "## Methodology — verification classes, the batch2 rule, "
        "the source ladder",
        "Verification classes (every claim in this package belongs to "
        "exactly one):",
        "- read-back verified: a burn-log 'verified' event — the fuse "
        "word read back equals the intended word at burn time. The "
        "durable burn-log.jsonl in this zip evidences THIS class and "
        "nothing more.",
        "- functional-boot confirmed: the card powered up and worked "
        "after the burn — backed by boot/campaign records, NEVER by a "
        "read-back line alone. Where any UI badge says a card 'came "
        "back working', that is THIS class, and the burn log does not "
        "prove it.",
        "- bench-record external: the claim is carried by a dated bench "
        "artifact outside this card's own history (the 65-bench record, "
        "the GPU2 journal+dump pair). Those artifacts ride this zip "
        "under evidence/ when the store has them; otherwise "
        "provenance-gaps.md names the missing file. An external record "
        "is never silently assumed, and honesty is never upgraded: an "
        "external artifact evidences read-back, not a functional boot.",
        "batch2 union rule (master plan): a chain-1 block rides the "
        "master plan when ANY selected feature changes it OR it is a "
        "batch2 zero-record block — the UNION of the two sets. The "
        "zero-record blocks are chain-1 blocks " + zero + " "
        "(MASTER_ZERO_RECORD_BLOCKS); the rule fires whenever any "
        "compute-unlock chain-1 feature is selected, because the "
        "ground-truth signed plan burns them unconditionally — field "
        "coverage of them by individual features is coincidental, "
        "never the basis (evidence/220 section 6.5).",
        "zero-record semantics: at those blocks the signed batch2 plan "
        "burns a WHOLE-BLOCK ZERO record (signed words 0x00000241 / "
        "0x00000681 / 0x000006C1, data16 0x0000). Every master-plan "
        "entry so produced is tagged zero_record=true with provenance "
        "'" + MASTER_ZERO_PROVENANCE + "' — tagged, never silent "
        "(rule R5) — and the record is not placement-bound: the queue "
        "allocates its row at burn time.",
        "Source ladder (human chip <- raw evidence token; the "
        "WORST-ranked token among a feature's sources decides its "
        "chip — no face can ever upgrade a weaker provenance):",
        "- raw token starting 'verified burn — ' -> chip 'Verified' "
        "(TESTED_BENCH: a dated burn record of THIS machine, burned "
        "and read back here);",
        "- raw token starting 'burned-anywhere survived — ' -> chip "
        "'Field-tested' (TESTED_ANY — "
        "owner "
        "ruling 2026-12-16: a word burned on any real card that was not "
        "bricked by it counts as a successful test; the token names the "
        "post-burn dumps that read the burned word back, i.e. the "
        "survival evidence);",
        "- raw token starting 'ALLSPARK.md' -> chip 'Untested' "
        "(GUIDE_ONLY: comes from the unlock guide data shipped with "
        "this tool; no burn of this exact value is on record);",
        "- raw token matching 'batch<N>-tested…' (e.g. '"
        + MASTER_ZERO_PROVENANCE + "') -> chip 'Field-tested' "
        "(TESTED_ANY — owner ruling 2026-12-16: the batch2 "
        "words were burned on real cards that came back working; the raw "
        "token stays verbatim here);",
        "- anything else -> 'Calculated' "
        "(fail-closed).",
        "The raw machine tokens ship verbatim in inventory-live.json "
        "(features[].source); this ladder maps them to the four human "
        "strings, so every tooltip/chip claim resolves offline against "
        "this package alone.",
    ]


def _rr_bullets(L):
    return sum(1 for x in L if x.startswith("- "))


def _report_burned_names(facts, entries):
    """Task 146: which FEATURES the journal's burns are attributable to,
    using ONLY the report's own facts — the inventory payload's
    planner-derived field spans (chain/start/width, native rows) plus
    the planner's own FF-word decode and column allowlist. An FF record
    word credits every feature whose declared span covers its
    (chain, block); a native change credits the feature owning the
    (row, bit) it moved; DEVID words credit the identity stage. Returns
    a set; an empty set is an honest 'cannot attribute', never a guess."""
    names = set()
    try:
        try:
            from . import ga100_ff as ff
        except ImportError:
            import ga100_ff as ff
        span = {}
        colb = {}
        for ft in ((facts.get("inventory") or {}).get("features") or []):
            fname = ft.get("name")
            if fname not in ff.FEATURES:
                continue
            for fd in ft.get("fields") or []:
                if fd.get("chain") is not None and fd.get("start") is not None:
                    for i in range(int(fd.get("width") or 0)):
                        span.setdefault(
                            (fd["chain"], (fd["start"] + i) // 16),
                            set()).add(fname)
        for feat, cfs in ff.COLUMN_FEATURES.items():
            for cf in cfs:
                # native columns burn a primary and a redundant copy
                for r in (cf.row, cf.row + 1):
                    colb.setdefault(r, []).append((feat, cf.burn_bit))
        for e in entries:
            if _fr_devid_names(e.get("word") if e["verify"] != "FAIL"
                               else e.get("new")):
                names.add("devid")
                continue
            try:
                row = int(e["row"])
            except (KeyError, TypeError, ValueError):
                continue
            w = e.get("word") if e.get("word") is not None else e.get("new")
            if not isinstance(w, int):
                continue
            if FF_START <= row <= FF_END and not (w >> 5) & 1:
                d = ff_decode(w)
                names |= span.get((d["chain"], d["block"]), set())
                continue
            old = e.get("old")
            diff = (old if isinstance(old, int) else 0) ^ w
            for feat, bit in colb.get(row, []):
                if (diff >> bit) & 1:
                    names.add(feat)
    except Exception:
        # the lede must never break the report; attribution failure
        # simply yields the honest cannot-attribute line below
        return set()
    return names


def render_report_md(facts, comps):
    """The human report — CONCISE HIERARCHY (task-129 owner rule,
    task-146 lede-first amendment, task-148 human-first header):
    (0) SIX plain non-blank lines above the first '## ' section, in
    order: card name + serial, one plain safety sentence, the computed
    'what changes' line, one plain next-step sentence, then the START
    of the 'What these burns do' lede (title + first line; the lede's
    remaining lines and its fixed closing continue verbatim above the
    table inside the first section);
    (1) every technical header datum (generated-by/build line, chip
    key + sources, BDF, journal counts, boot ids, source shas) moved
    into the FIRST details drawer 'Technical identity & build data';
    (2) THE BURN TABLE UNABRIDGED (row -> word -> block — the burn data
    is never compressed, every journal entry stays visible);
    (3) EVERYTHING else — identity prose, per-block explanations,
    provenance paragraphs (block 27 verbatim), the buffer story, stock
    decode, environment, receipts, troubleshooting — behind collapsed
    <details> sections titled with the block/word they explain; nothing
    is removed, only hidden one click deeper;
    (4) one line per warning: duplicate caveats never print twice (the
    mandated brick-risk copies elsewhere in the console are separate
    safety surfaces and are NOT deduped or touched here).
    FR-1 everywhere: only claims the dumps/journal support; every
    missing artifact is spelled out as 'not captured'."""
    W = set()
    jrn = facts.get("journal") or {}
    entries = jrn.get("entries") or []
    # ---- task 146 lede: the FIRST thing after the title — at most 5
    # plain lines + the fixed closing, built from this report's own
    # inventory summaries (the same strings the collapsed sections and
    # the sheets render) and the journal's own attribution.
    try:
        try:
            from . import ga100_ff as _ff
        except ImportError:
            import ga100_ff as _ff
        _sum = {}
        for _src in (facts.get("inventory"), facts.get("stock_features")):
            for ft in ((_src or {}).get("features") or []):
                if ft.get("name"):
                    _sum.setdefault(ft["name"], ft.get("summary"))
        _names = _report_burned_names(facts, entries)
        if entries and not _names:
            _empty = ("these burns are recorded below — from this card's "
                      "data they cannot be tied to specific features")
        elif entries:
            _empty = None
        else:
            _empty = "no burns are recorded for this card yet"
        _lede = _burn_lede(_names, lambda n: _sum.get(n), _ff.FEATURES,
                           _lede_per_fbp_gb(facts.get("bdf")), _empty)
        lead_block = [f"**{_lede['title']}**"] \
            + [f"- {x}" for x in _lede["lines"]] + [_lede["closing"]]
    except Exception:
        lead_block = [f"**{_LEDE_TITLE}**",
                      "- the plain summary cannot be built right now — "
                      "every burn is listed in full below",
                      _LEDE_CLOSING]
    # ---- task 148: human-first header — SIX non-blank lines maximum
    # above the first '## ' section (owner: the first screen must read
    # like an answer, not a manifest): (1) card name + serial only,
    # (2) ONE plain safety sentence, (3) the existing computed
    # what-changes line, (4) ONE plain next-step sentence from the
    # queue/journal state, (5)-(6) the START of the task-146 lede
    # (title + first line). The lede's remaining lines and its fixed
    # closing lead the burn-table section below — every sentence
    # verbatim, in order. All technical header data (chip key + key
    # source, boot ids, journal counts, generated-by/build line,
    # source shas, the 'everything below' prose) MOVED, verbatim, into
    # the first details drawer (_rr_identity).
    head = [f"# GA100 full unlock report — CMP 170HX, serial "
            f"{facts['serial'] or NOT_CAPTURED}"]
    _nf = sum(1 for e in entries if e["verify"] == "FAIL")
    # task 154 (153 MAJOR): `entries` is THIS card's only — the facts
    # layer routes foreign-chip events to their own labelled drawer —
    # so an UNRESOLVED row here is a recorded conflict on the SELECTED
    # chip (a command with no later verdict for its row anywhere in the
    # journal). journal_uncertain is a last-event walk that ANY later
    # verified can clear; a row that never got a verdict stays
    # unresolved forever and must never fall through to the safe
    # sentence either.
    _nu = sum(1 for e in entries if e["verify"] == "UNRESOLVED")
    _blocked = False
    if facts.get("journal_error"):
        verdict = ("Blocked — this card's burn record cannot be read; "
                   "treat every burn claim as unverified until it is "
                   "re-read.")
        _blocked = True
    elif _nf:
        verdict = (f"Do not proceed — {_nf} recorded burn(s) failed "
                   "verification; re-read the card before burning "
                   "anything else.")
        _blocked = True
    elif _nu:
        verdict = (f"Do not proceed — {_nu} recorded burn(s) have no "
                   "verification yet; re-read the card before burning "
                   "anything else.")
        _blocked = True
    elif jrn.get("journal_uncertain"):
        verdict = ("Do not proceed — a burn may have latched without a "
                   "confirmation read; re-read the card before burning "
                   "anything else.")
        _blocked = True
    else:
        # task-227c fix 5 (227q Q3.1): the bare 'safe' sentence may only
        # be claimed when the card's STARTING point is itself
        # trustworthy — mirror the console's honest predicates: a stock
        # dump the planner cannot decode, or captured dumps in which NO
        # dump carries this card's chip key, means this report cannot
        # vouch for the stock state even with a clean journal. A fresh
        # card with NO dumps captured is unchanged: nothing recorded
        # conflicts, and nothing was claimed about stock.
        _df = (facts.get("dumps") or {}).get("dumps") or []
        _cav = []
        if facts.get("stock") and facts.get("stock_features_error"):
            _cav.append("the stock dump could not be decoded by the "
                        "planner")
        if _df and not any(d.get("chip_match") for d in _df):
            _cav.append("no captured dump carries this card's chip key")
        if _cav:
            verdict = ("Do not proceed — " + "; ".join(_cav)
                       + "; re-read the card before burning anything "
                       "else.")
            _blocked = True
        else:
            verdict = ("Safe to proceed — nothing on this card conflicts "
                       "with the plan.")
    head.append(verdict)
    _sm = None
    for src in (facts.get("inventory"), facts.get("stock_features")):
        for ft in ((src or {}).get("features") or []):
            m = re.search(r"FF topology (\d+) -> (\d+) SMs",
                          str(ft.get("summary") or ""))
            if m:
                _sm = f"SM {m.group(1)} -> {m.group(2)}"
                break
        if _sm:
            break
    _suc = _fr_devid_names
    _devid = bool(entries) and any(
        _suc(e.get("word") if e["verify"] != "FAIL" else e.get("new"))
        for e in entries)
    _nfeat = sum(1 for ft in ((facts.get("inventory") or {}).get(
        "features") or []) if ft.get("status") == "available")
    _chg = ", ".join(x for x in (
        _sm, f"{_nfeat} feature(s) still unlockable" if _nfeat else None,
        "DEVID rebrand recorded in the journal" if _devid else None) if x)
    _fallback = "no unlockable delta recorded — see the stock state section"
    head.append(f"What changes: {_chg or _fallback}")
    # next step — ONE plain sentence from the queue/journal state
    # (task 154 MINOR A: journal_error is checked FIRST — it also sets
    # _blocked in the verdict chain above, so the old `elif` ordering
    # made this cold-boot sentence unreachable)
    if facts.get("journal_error"):
        _next = ("Next: re-read the card on a cold boot so its burn "
                 "record can be checked, then continue with the plan.")
    elif _blocked:
        _next = ("Next: verify the last pass first: re-read the card "
                 "before burning anything else.")
    else:
        # task 154 MINOR B/C: 'at its recorded target' may only be
        # claimed from a READABLE inventory (absent/unreadable data is
        # a cannot-determine, never a no-burns assertion), and a pass
        # number may only come from a feature that CARRIES one — the
        # old `or 2` guessed pass 2 for pass-less features.
        _inv = facts.get("inventory")
        _inv_ok = (not facts.get("inventory_error")
                   and isinstance(_inv, dict)
                   and isinstance(_inv.get("features"), list))
        _avail = [ft for ft in ((_inv.get("features") or [])
                                if _inv_ok else [])
                  if ft.get("status") == "available"]
        _passes = sorted({int(ft["pass"]) for ft in _avail
                          if isinstance(ft.get("pass"), int)})
        if not _inv_ok:
            _next = ("Next: cannot tell what to burn next — the card's "
                     "feature list could not be read; re-read the card "
                     "first.")
        elif _passes:
            _next = (f"Next: burn pass {_passes[0]} on a cold card, "
                     "then verify by cold restart.")
        elif _avail:
            _next = ("Next: burn the next pass on a cold card, then "
                     "verify by cold restart.")
        else:
            _next = ("Next: no burns pending — this card is at its "
                     "recorded target.")
    head.append(_next)
    head.append("")
    # task-148: the top block ends after the lede START (title + first
    # line = lines 5-6); the lede's remaining lines and its fixed
    # closing continue verbatim inside the first section, above the
    # table they introduce.
    head += lead_block[:2]
    head.append("")
    # --------------------------------------------- unabridged burn table
    _rest = lead_block[2:-1]  # overflow lede lines (may be empty)
    tbl_title = ["## What has been burned so far", ""] \
        + (_rest + [""] if _rest else []) \
        + [lead_block[-1], "",
           # task-172 (174 HIT-2): plain 'burn-log entry' — 'journal' is
           # banned in the default-visible body (P70-148-SUBNOTE pins the
           # new phrase).
           "The table below is unabridged — every burn-log entry, "
           "grouped by pass.", ""]
    T, O = _rr_burn(facts, W)
    # -------------------------------------------------- collapsed parts
    stock_L, feat_L, hex_L = _rr_stock(facts, W)
    env_L, art_L = _rr_env({**facts, "_comps": comps}, W)
    blk_L = _rr_feature_details(_rr_burn_words(jrn), jrn, W)
    parts = []
    parts += _rr_details("Technical identity & build data",
                         _rr_identity(facts, W))
    parts += _rr_details(
        "Original identity (permanent, factory — 10de:20c2)",
        _rr_original(facts, W))
    parts += _rr_details("Card identity — device before/after, DEVID "
                         "journal lines, subsystem, PCIe link, firmware "
                         "and nvflash", _rr_card(facts, W))
    parts += _rr_details(
        "Stock state at first sight — oldest chip-matched dump through "
        "the planner's inventory layer",
        stock_L + feat_L + [""] + _rr_details(
            "Raw row hex — stock appendix (UNABRIDGED)", hex_L))
    parts += blk_L
    parts += _rr_details(
        "Block 27 provenance (chain 1 block 27 — word meaning, "
        "ALLSPARK status, boot-replay warning)",
        ["## Provenance of the original identity",
         "- " + _B27_PROVENANCE_MD,
         "- impact: " + _B27_IMPACT_MD])
    parts += _rr_details(
        "Burn-row placement and buffer story — where these rows live "
        "and why",
        ["## Where these burns live and why",
         "- Planned rows: " + _BUFFER_MD])
    parts += _rr_other_cards(facts, W)
    parts += _rr_details("Environment — console build, python/host, "
                         "driver, update, campaign", env_L)
    if art_L:
        parts += _rr_details("Artifacts in this package", art_L)
    # task-227c fix 2/3: methodology + verification classes ABOVE the
    # troubleshooting notes — the audit trail reads methodology-then-
    # how-to-re-verify, and both are collapsed like every other deep
    # section (the six-line human header is untouched).
    parts += _rr_details(
        "Methodology — verification classes, the batch2 rule, the "
        "source ladder", _rr_method())
    parts += _rr_details(
        "Troubleshooting notes — how to re-verify every claim",
        _rr_trouble(facts))
    parts += O
    return "\n".join(head + tbl_title + T + [""] + parts) + "\n"


def _rr_burn_words(jrn):
    """Planned/landed change rows for the per-block sections: the journal
    entries themselves carry the burned word — one row per burned word."""
    out = []
    for e in (jrn or {}).get("entries") or []:
        w = e.get("word") if e.get("word") is not None else e.get("new")
        try:
            out.append({"row": int(e["row"]), "after": int(w)})
        except (KeyError, TypeError, ValueError):
            continue
    return out


class ChipWitnessMismatch(ValueError):
    """task 226 F4: full_report's fail-closed chip-witness refusal. It
    stays a ValueError (every existing `except ValueError` keeps working)
    but is typed so the HTTP layer can answer a proper 409 + reason
    instead of a bare 500 — the mismatch is an expected, explainable
    state (the card changed under the selection), not a server fault."""


def full_report(bdf=None, chip=None):
    """(manifest, zip_bytes, filename) — the save-forever package, built
    ENTIRELY in memory before the caller answers (support_bundle's
    build-then-200 pattern: the client never sees a partial zip).
    Serials stay out of the download name: unlock-report-<utc>.zip.

    G12 (143 sweep): `chip` is the caller's LIVE witness. bdf selects
    the slot (effective default when the caller has no selection — the
    old unparameterized behaviour); when a witness is given the package
    is PINNED to that chip: the slot answering a different chip (or no
    chip at all) raises fail-closed instead of presenting the effective
    slot's report as the selected card's. The report body is already
    chip-scoped (dump membership by chip key, other-cards/slot history
    only in labelled sections — facts layer, task-126 re-audit); this
    closes the wrong-slot mis-selection in front of that."""
    if chip:
        tb = _target_bdf(bdf) or CFG["bdf"]
        live = live_chip(tb)[0] if tb else None
        if live != chip:
            raise ChipWitnessMismatch(
                f"chip witness mismatch: selection says {chip}, slot "
                f"{tb or 'no target'} answers {live or 'no witness'} — "
                "the card changed under the selection; reopen the "
                "report from the current card")
    facts = report_facts(bdf)
    comps = fr_components(facts)
    # task-227c fix 1: resolve the cited external evidence BEFORE
    # rendering — report.md's artifact list, manifest.evidence and the
    # zip members must agree on exactly what was bundled vs named absent.
    try:
        ev_members, ev_rows = _fr_evidence_bundle(facts)
        ev_err = None
    except Exception as e:                       # noqa: BLE001 — boundary
        ev_members, ev_rows, ev_err = {}, [], f"{type(e).__name__}: {e}"
    facts["_evidence"] = ev_rows
    attr_md, gaps_md = _fr_evidence_notes(ev_rows, ev_err)
    md, md_err = fr_isolated(lambda: render_report_md(facts, comps))
    report_json = {
        "kind": "ga100-full-unlock-report",
        "generated_utc": facts["generated_utc"],
        "serial": facts["serial"], "serial_source": facts["serial_source"],
        "chip": facts.get("chip"), "chip_source": facts.get("chip_source"),
        "bdf": facts["bdf"],
        "identity": {"original": {"name": "CMP 170HX",
                                  "device": "10de:20c2",
                                  "serial": facts["serial"],
                                  "chip": facts.get("chip"),
                                  "note": "permanent factory identity — "
                                          "stated even after a DEVID burn"},
                     "device_before": (facts["stock"] or {}).get(
                         "dump", {}).get("device") if facts.get("stock")
                     else None,
                     "device_before_dump": (facts["stock"] or {}).get("rel"),
                     "device_after": (facts.get("live") or {}).get("device")
                         if isinstance(facts.get("live"), dict) else None,
                     "lspci": facts.get("identity_lspci"),
                     "devid_journal": [
                         {"row": e["row"], "fields": _fr_devid_names(
                             e.get("word")), "verify": e["verify"],
                          "ts": e.get("ts")}
                         for e in (facts.get("journal") or {}).get(
                             "entries", [])
                         if _fr_devid_names(e.get("word"))]},
        "stock": {"dump": facts["stock"]["rel"] if facts.get("stock")
                  else None,
                  "started": (facts["stock"] or {}).get("dump", {}).get(
                      "started") if facts.get("stock") else None,
                  "features": facts.get("stock_features"),
                  "features_error": facts.get("stock_features_error"),
                  "hex_annotations": _stock_hex_annotations(
                      (rowinfo.dump_words((facts["stock"] or {}).get("dump"))
                       if facts.get("stock") else None),
                      (facts.get("journal") or {}).get("entries"))
                      if facts.get("stock") else {}},
        "burned": (facts.get("journal") or
                   {"error": facts.get("journal_error")}),
        "last_preview_validity": facts.get("last_preview_validity"),
        "environment": {"version": version_info(),
                        "python": sys.version.split()[0],
                        "platform": sys.platform,
                        "hostname": socket.gethostname(),
                        "kernel": os.uname().release,
                        "nvflash": facts.get("nvflash"),
                        "nvflash_error": facts.get("nvflash_error"),
                        "driver": facts.get("driver"),
                        "driver_error": facts.get("driver_error"),
                        "update": facts.get("update"),
                        "update_error": facts.get("update_error")},
        "components": _comp_manifest(comps),
    }
    rj_bytes = _fr_pii_scrub_bytes(
        json.dumps(report_json, indent=1, default=str).encode())

    # members: report.md + report.json + per-serial dump copies
    # (serial-stamped paths for privacy) + the shared components
    # + task-227c: the cited-evidence bundle (evidence/), its
    # attribution note, and provenance-gaps.md (always present).
    # EVERY text member passes through the pII scrub.
    members = {}
    files = []
    if md is not None:
        members["report.md"] = _fr_pii_scrub_bytes(
            md if isinstance(md, bytes) else md.encode())
    files.append({"name": "report.md", "present": md is not None,
                  "bytes": len(members.get("report.md", b"")),
                  "error": md_err})
    members["report.json"] = rj_bytes
    files.append({"name": "report.json", "present": True,
                  "bytes": len(rj_bytes), "error": None})
    size = sum(len(b) for b in members.values())
    dumps = (facts.get("dumps") or {}).get("dumps") or []
    kept, dropped = [], []
    for d in dumps:                        # oldest first
        raw = _fr_pii_scrub_bytes(d["raw"])
        size += len(raw)
        if size > BUNDLE_CAP and kept:
            dropped.append(d["rel"])       # keep oldest + newest fit rule
            continue
        members[f"dumps/{_fr_member_rel(d['rel'])}/dump.json"] = raw
        kept.append(d["rel"])
    for rel in kept:
        name = f"dumps/{_fr_member_rel(rel)}/dump.json"
        files.append({"name": name, "present": True,
                      "bytes": len(members[name]), "error": None})
    for name in sorted(ev_members):
        members[name] = _fr_pii_scrub_bytes(ev_members[name])
        files.append({"name": name, "present": True,
                      "bytes": len(members[name]), "error": None})
    for name, text in (("evidence/ATTRIBUTION.md", attr_md),
                       ("provenance-gaps.md", gaps_md)):
        members[name] = _fr_pii_scrub_bytes(text.encode())
        files.append({"name": name, "present": True,
                      "bytes": len(members[name]), "error": None})
    for c in _comp_manifest(comps):
        if c["present"] and c["path"] not in members:
            # pack EVERY present component: files[] below claims each
            # one is inside the zip, so the zip must actually carry it
            data = next(x["data"] for x in comps if x["path"] == c["path"])
            members[c["path"]] = data
        # the manifest names entries BY THEIR ZIP PATH (what a downloader
        # will find inside); the internal snake_case key stays readable
        # via the path field
        fe = dict(c)
        fe["name"] = c["path"] or c["name"]
        files.append(fe)
    files.append({"name": "manifest.json", "present": True, "bytes": 0,
                  "error": None})
    missing = [c for c in _comp_manifest(comps) if not c["present"]]
    if md_err:
        missing.insert(0, {"name": "report.md", "path": "report.md",
                           "present": False, "bytes": 0, "error": md_err})
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    fname = f"unlock-report-{stamp}.zip"
    manifest = {"kind": "ga100-full-unlock-report",
                "generated_utc": facts["generated_utc"],
                "zip_name": fname,
                "card": {"serial": facts["serial"],
                         "serial_source": facts["serial_source"],
                         "chip": facts.get("chip"),
                         "chip_source": facts.get("chip_source"),
                         "bdf": facts["bdf"]},
                "dumps": {"for_serial": facts["serial"],
                          "copied": kept, "dropped_over_cap": dropped,
                          "unreadable": (facts.get("dumps") or {}).get(
                              "unreadable", []),
                          "error": facts.get("dumps_error")},
                # task-227c fix 1: the manifest declares the cited-
                # evidence outcome too — what shipped, what is missing.
                "evidence": {
                    "bundled": [r["member"] for r in ev_rows
                                if r["status"] == "bundled"],
                    "missing": [r["artifact"] for r in ev_rows
                                if r["status"] != "bundled"],
                    "note": "cited external artifacts ride evidence/ with "
                            "attribution notes; anything absent is named "
                            "in provenance-gaps.md — never silently "
                            "omitted",
                    **({"scan_error": ev_err} if ev_err else {})},
                "files": files, "missing": missing,
                "note": "serials stay out of the download name; "
                        "board serials appear inside report.md"}
    # task-172 (174 HIT-3): the manifest may not misreport its own size.
    # One patch pass can never settle it (claiming "21228" instead of "0"
    # makes the document longer), so iterate to the fixed point where the
    # claimed bytes EQUAL the serialized length, then ship that exact
    # bytes. (The digit-count map is monotone — this converges; the guard
    # only fails honestly, claiming null, on a pathological non-fixpoint.)
    _self = next(fe for fe in files if fe["name"] == "manifest.json")
    _self["bytes"] = 0
    mjson = _fr_pii_scrub_bytes(
        json.dumps(manifest, indent=1, default=str).encode())
    for _ in range(16):
        _self["bytes"] = len(mjson)
        nxt = _fr_pii_scrub_bytes(
            json.dumps(manifest, indent=1, default=str).encode())
        if nxt == mjson:
            break
        mjson = nxt
    else:
        _self["bytes"] = None
        mjson = _fr_pii_scrub_bytes(
            json.dumps(manifest, indent=1, default=str).encode())
    members["manifest.json"] = mjson

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name in sorted(members):
            zf.writestr(name, members[name])
    return json.loads(mjson), buf.getvalue(), fname


# ---------------------------------------------------------------- http
# The GUI's 1 s poll trio floods the log tail; count them and emit one
# summary line per POLL_SUMMARY_S so the silence is provable.
POLL_PATHS = {"/api/live", "/api/glitch/status", "/api/gpus",
              "/api/flash/status", "/api/memory-window", "/api/oc",
              "/api/syslog"}
POLL_SUMMARY_S = 300
_poll = {"n": 0, "since": time.monotonic()}


class Handler(BaseHTTPRequestHandler):
    # DOCUMENTED (fuzz F2/F3 — stdlib behaviour, deliberately NOT fixed):
    # this surface implements only GET and POST. Any other method (HEAD,
    # OPTIONS, …) is answered by BaseHTTPRequestHandler itself with
    # 501 Unsupported method as text/html, and request header lines over
    # _MAXLINE (64 KB) get a stdlib 431 text/html — both are produced by
    # the stdlib before do_GET/do_POST run, so they bypass the console's
    # {"error": str} JSON channel. Accepted as-is on a localhost-only
    # console; the fuzz suite keeps strict xfails with reasons prefixed
    # DOCUMENTED-STDLIB. See rev-19-fuzz.md.
    server_version = "ga100vfi-console/1.0"

    def _send(self, code, body, ctype):
        data = body if isinstance(body, bytes) else body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _host_ok(self) -> bool:
        host = (self.headers.get("Host") or "").split(":")[0].strip("[]")
        if not host or host == "localhost" or host.startswith("127.") \
                or _IPV4_RE.match(host) or ":" in host:
            return True
        self._send(403, json.dumps(
            {"error": f"Host {host!r} rejected — use the host IP or "
                      f"localhost (DNS-rebinding guard)"}), "application/json")
        return False

    def _origin_ok(self) -> bool:
        origin = (self.headers.get("Origin") or "").strip()
        if not origin:
            return True                    # non-browser clients (curl, scripts)
        host = (self.headers.get("Host") or "").split(":")[0].strip("[]")
        ohost = origin.split("://", 1)[-1].split(":")[0].strip("[]")
        if ohost == host:
            return True
        self._send(403, json.dumps(
            {"error": f"cross-origin {origin!r} rejected (CSRF guard)"}),
            "application/json")
        return False

    def do_GET(self):
        if not self._host_ok():
            return
        parts = urlsplit(self.path)
        path = parts.path
        qs = {k: v[0] for k, v in
              parse_qs(parts.query, keep_blank_values=True).items()}
        try:
            if path in ("/", "/index.html"):
                with open(CFG["html"], "rb") as f:
                    self._send(200, f.read(), "text/html; charset=utf-8")
            elif path == "/favicon.ico":
                # task 226 F5: real icon on the console origin (live and
                # mock alike) — the browser's automatic request must never
                # log a 404 again.
                self._send(200, _FAVICON, "image/x-icon")
            elif path == "/api/live":
                bdf = qs.get("bdf")
                if bdf and bdf != effective_bdf(fd.find_ga100s()):
                    # non-watched GPU: on-demand pure-read probe, same
                    # safety rule as the poller — never probe while nvidia
                    # is bound (GSP wedge risk)
                    if not valid_bdf(bdf):
                        return self._send(200, json.dumps(
                            {"error": f"{bdf} is not a GA100 on this host"}),
                            "application/json")
                    if CFG["mock"]:
                        return self._send(200, json.dumps(
                            {"error": "mock mode serves the default card only"}),
                            "application/json")
                    if not card_lock.acquire(timeout=2.0):
                        return self._send(200, json.dumps(
                            {"error": "card busy (campaign or dump in progress)"}),
                            "application/json")
                    try:
                        drv = driver_of(bdf)
                        if drv and "nvidia" in drv:
                            snap = {"paused": f"driver '{drv}' bound — raw BAR0 "
                                    f"live view disabled (Drivers tab -> "
                                    f"Unload nvidia stack to resume)",
                                    "driver": drv, "bdf": bdf,
                                    "ts": datetime.now().isoformat(timespec="seconds")}
                            enrich_paused(snap, bdf)
                        else:
                            snap = probe(bdf)
                    except Exception as e:
                        snap = {"error": f"probe failed: {e}"}
                    finally:
                        card_lock.release()
                    # rail identity for a non-watched card: the CACHED
                    # chip witness only (a cache miss reads nothing here —
                    # live_chip would deadlock against this held lock)
                    _li2: dict = {"chip": (LIVE_CHIP.get(bdf)
                                           or {}).get("chip")}
                    snap.update(_li2)
                    return self._send(200, json.dumps(snap), "application/json")
                snap = live_snapshot()
                snap["version"] = version_info()
                self._send(200, json.dumps(snap), "application/json")
            elif path == "/api/full":
                code, payload = full_dump(qs.get("bdf"))
                self._send(code, json.dumps(payload, default=str),
                           "application/json")
            elif path == "/api/dumps":
                self._send(200, json.dumps(dumps_list(qs.get("bdf")), default=str),
                           "application/json")
            elif path == "/api/dumps/get":
                code, payload = dumps_get(qs.get("dir"))
                self._send(code, json.dumps(payload, default=str),
                           "application/json")
            elif path == "/api/stock":
                self._send(200, json.dumps(
                    stock_api(qs.get("bdf"), qs.get("serial")), default=str),
                           "application/json")
            elif path == "/api/glitch/status":
                self._send(200, json.dumps(glitch_status(), default=str),
                           "application/json")
            elif path == "/api/oc":
                self._send(200, json.dumps(oc_status()), "application/json")
            elif path == "/api/memory-window":
                self._send(200, json.dumps(memory_window_status()),
                           "application/json")
            elif path == "/api/flash/status":
                self._send(200, json.dumps(flash_status_api()),
                           "application/json")
            elif path == "/api/adc":
                self._send(200, json.dumps(adc_probe_api()),
                           "application/json")
            elif path == "/api/adc/trace":
                with trace_lock:
                    _tb = {"meta": TRACE["meta"], "data": TRACE["data"]}
                self._send(200, json.dumps(_tb), "application/json")
            elif path == "/api/adc/stream":
                self._send(200, json.dumps(adc_stream_poll_api(qs)),
                           "application/json")
            elif path == "/api/burn/check":
                try:
                    row = int(qs.get("row", "-1"))
                    value = int(qs.get("value", "0"), 0)
                except ValueError:
                    row, value = -1, 0
                self._send(200, json.dumps(burn_check(row, value,
                                                      qs.get("mirror") == "1",
                                                      qs.get("bdf")),
                                           default=str), "application/json")
            elif path == "/api/burn/last":
                pv = _load_state("last-preview.json")
                valid, reason = (False, "no stored preview")
                if pv is not None:
                    # task-129 (130 row 12): validity is judged against
                    # the SELECTED card's identity, not the config slot
                    _c, _s = live_identity(qs.get("bdf"))
                    valid, reason = preview_validity(pv, _c, _s)
                self._send(200, json.dumps(
                    {"preview": pv,
                     "validity": {"valid": valid, "reason": reason},
                     "burn": _load_state("last-burn.json")},
                    default=str), "application/json")
            elif path == "/api/burn/history":
                self._send(200, json.dumps(
                    burn_history_api(qs.get("bdf"), qs.get("chip")),
                    default=str), "application/json")
            elif path == "/api/system/reboot/status":
                self._send(200, json.dumps(cold_reboot_status_api(),
                                           default=str), "application/json")
            elif path == "/api/ports":
                self._send(200, json.dumps(serial_ports(), default=str),
                           "application/json")
            elif path == "/api/gpus":
                self._send(200, json.dumps(gpu_list(), default=str),
                           "application/json")
            elif path == "/api/gpus/all":
                self._send(200, json.dumps(gpus_all(), default=str),
                           "application/json")
            elif path == "/api/ff/layout":
                self._send(200, json.dumps(ff_layout(qs.get("bdf")),
                                           default=str),
                           "application/json")
            elif path == "/api/inventory":
                self._send(200, json.dumps(inventory_api(qs.get("bdf")),
                                           default=str),
                           "application/json")
            elif path == "/api/feature/sheet":
                self._send(200, json.dumps(
                    feature_sheet_api(qs.get("name"), qs.get("bdf")),
                    default=str), "application/json")
            elif path == "/api/rebrand/plan":
                self._send(200, json.dumps(rebrand_plan(qs.get("sku"),
                                                        qs.get("bdf"),
                                                        qs.get("taken")),
                                           default=str), "application/json")
            elif path == "/api/driver":
                self._send(200, json.dumps(driver_state(), default=str),
                           "application/json")
            elif path == "/api/vbios/list":
                self._send(200, json.dumps(vbios_list_api(qs.get("bdf")),
                                           default=str),
                           "application/json")
            elif path == "/api/update/check":
                self._send(200, json.dumps(
                    update_check_api(bool(qs.get("force")))),
                    "application/json")
            elif path == "/api/vbios/browse":
                self._send(200, json.dumps(vbios_browse_api(qs.get("dir")),
                                           default=str), "application/json")
            elif path == "/api/inforom/list":
                self._send(200, json.dumps(inforom_list_api(qs.get("bdf")),
                                           default=str), "application/json")
            elif path == "/api/inforom/browse":
                self._send(200, json.dumps(inforom_browse_api(qs.get("dir")),
                                           default=str), "application/json")
            elif path == "/api/gpu":
                self._send(200, json.dumps(gpu_info(qs.get("bdf")),
                                           default=str), "application/json")
            elif path == "/api/hbm":
                self._send(200, json.dumps(_hbm_enrich(
                    hbm_probe.hbm_info(qs.get("bdf"))),
                                           default=str), "application/json")
            elif path == "/api/syslog":
                self._send(200, json.dumps(syslog_api(qs)),
                           "application/json")
            elif path == "/api/dmesg":
                self._send(200, json.dumps(
                    {"tail": dmesg_tail(),
                     "ts": datetime.now().isoformat(timespec="seconds")},
                    default=str), "application/json")
            elif path == "/api/actions":
                self._send(200, json.dumps(user_actions_api()),
                           "application/json")
            elif path == "/api/bound_dump/preflight":
                code, payload = bound_dump_preflight()
                self._send(code, json.dumps(payload, default=str),
                           "application/json")
            elif path == "/api/full_report":
                # whole package built in memory first (support_bundle's
                # pattern): a failure raises -> generic 500 + JSON, and
                # the client never sees a half-written manifest.
                # task 226 F4: the chip-witness mismatch is an expected
                # fail-closed state, not a server fault — answer 409 +
                # the verbatim reason (never a 500).
                try:
                    manifest, _zbytes, _fname = full_report(qs.get("bdf"),
                                                            qs.get("chip"))
                except ChipWitnessMismatch as e:
                    self._send(409, json.dumps({"error": str(e)}),
                               "application/json")
                    return
                self._send(200, json.dumps(manifest, default=str),
                           "application/json")
            elif path == "/api/full_report/zip":
                try:
                    _manifest, data, fname = full_report(qs.get("bdf"),
                                                         qs.get("chip"))
                except ChipWitnessMismatch as e:
                    self._send(409, json.dumps({"error": str(e)}),
                               "application/json")
                    return
                self.send_response(200)
                # zip bytes under the gzip label the console's downloads
                # already use (support_bundle parity); the payload is a
                # zip container (PK 03 04)
                self.send_header("Content-Type", "application/gzip")
                self.send_header("Content-Disposition",
                                 f'attachment; filename="{fname}"')
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(data)
            elif path == "/api/ff/combined.md":
                # task 119: the combined burn list as a markdown download —
                # bytes are built by the SAME _combined_markdown over the
                # SAME ff_plan_api payload the UI section renders from
                # (ff_combined_api re-runs that one function; no parallel
                # planner math). Refusals answer JSON, never a partial file.
                code, out = ff_combined_api(
                    {"features": [f for f in
                                  (qs.get("features") or "").split(",") if f],
                     "bdf": qs.get("bdf")})
                md = ((out.get("combined") or {}).get("markdown")
                      if code == 200 else None)
                if md is None:
                    self._send(code, json.dumps({"error": out.get("error",
                                               "combined list unavailable")}),
                               "application/json")
                else:
                    data = md.encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "text/markdown; "
                                                     "charset=utf-8")
                    self.send_header("Content-Disposition",
                                     'attachment; filename="ga100-combined'
                                     '-burn-list.md"')
                    self.send_header("Content-Length", str(len(data)))
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    self.wfile.write(data)
            elif path == "/api/master_plan":
                # task 221a: the SINGLE server-side master burn plan —
                # GET, read-only, mock-allowed (the same snapshot path
                # ff_plan_api uses). Optional ?features=a,b overrides the
                # batch2-equivalent default selection; unknown names
                # refuse 400. Refusals of the selection ride the payload.
                _mf = [x for x in (qs.get("features") or "").split(",") if x]
                # task 222: ?dir=<saved-dump-dir> plans the SAVED dump
                # (read-only review data, live card never consulted).
                code, payload = master_plan_api(qs.get("bdf"),
                                                _mf or None,
                                                qs.get("dir"))
                self._send(code, json.dumps(payload, default=str),
                           "application/json")
            elif path == "/api/support_bundle":
                # built fully in memory first — a failure raises and the
                # generic handler below sends 500 + JSON, never a partial file
                data, fname = support_bundle()
                self.send_response(200)
                self.send_header("Content-Type", "application/gzip")
                self.send_header("Content-Disposition",
                                 f'attachment; filename="{fname}"')
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(data)
            else:
                self._send(404, '{"error": "not found"}', "application/json")
        except BrokenPipeError:
            pass
        except Exception as e:
            try:
                self._send(500, json.dumps({"error": str(e)}), "application/json")
            except Exception:
                pass

    def do_POST(self):
        if not self._host_ok() or not self._origin_ok():
            return
        path = self.path.split("?")[0]
        try:
            length = min(int(self.headers.get("Content-Length") or 0),
                         1 << 20)     # cap at 1 MiB; JSON bodies are tiny
            body = json.loads(self.rfile.read(length) or b"{}") if length else {}
        except Exception:
            body = {}
        if not isinstance(body, dict):
            # Central body-parse guard (fuzz F1): every route below treats
            # the body as a mapping, so a top-level JSON string/number/
            # array/null would raise AttributeError deep inside and surface
            # as a 500. Refuse at the boundary on the one error channel.
            ulog(f"POST {path} non-object body -> HTTP 400")
            return self._send(400, json.dumps(
                {"error": "body must be a JSON object"}), "application/json")
        try:
            if path == "/api/glitch/start":
                resp = glitch_start(body)
            elif path == "/api/glitch/stop":
                glitch_stop.set()
                resp = {"stopping": True}
            elif path == "/api/revert":
                resp = vrm_revert_now(body)
            elif path == "/api/adc/stream_start":
                resp = adc_stream_start_api(body)
            elif path == "/api/adc/stream_stop":
                resp = adc_stream_stop_api()
            elif path == "/api/burn":
                resp = burn_api(body)
            elif path == "/api/burn/preview":
                resp = burn_preview_api(body)
            elif path == "/api/burn/check_queue":
                resp = check_queue_api(body)
            elif path == "/api/ff/plan":
                code, resp = ff_plan_api(body)
                ulog(f"POST {path} {_compact(body, 120)} -> HTTP {code} "
                     + _compact(resp.get("error") or "ok", 140))
                return self._send(code, json.dumps(resp, default=str),
                                  "application/json")
            elif path == "/api/ff/combined":
                code, resp = ff_combined_api(body)
                ulog(f"POST {path} {_compact(body, 120)} -> HTTP {code} "
                     + _compact(resp.get("error") or "ok", 140))
                return self._send(code, json.dumps(resp, default=str),
                                  "application/json")
            elif path == "/api/arm":
                resp = arm_api(body)
            elif path == "/api/burn/queue_start":
                resp = queue_start_api(body)
            elif path == "/api/dumps/dedupe":
                resp = dumps_dedupe(bool(body.get("apply")))
            elif path == "/api/pico/flash":
                resp = pico_flash_api(body)
            elif path == "/api/oc":
                resp = oc_api(body)
            elif path == "/api/memory-window":
                resp = memory_window_api(body)
            elif path == "/api/driver/op":
                resp = driver_op_api(body)
            elif path == "/api/system/reboot":
                resp = system_reboot_api(body)
            elif path == "/api/vbios/backup":
                resp = vbios_backup_api(body)
            elif path == "/api/update/apply":
                resp = update_apply_api(body)
            elif path == "/api/vbios/flash":
                resp = vbios_flash_api(body)
            elif path == "/api/inforom/backup":
                resp = inforom_backup_api(body)
            elif path == "/api/inforom/flash":
                resp = inforom_flash_api(body)
            elif path == "/api/inforom/ecc":
                resp = inforom_ecc_api(body)
            elif path == "/api/inforom/ecc_reset":
                resp = inforom_ecc_reset_api(body)
            elif path == "/api/bound_dump":
                code, resp = bound_dump_api()
                ulog(f"POST {path} -> HTTP {code} "
                     + _compact(resp.get("error") or "ok", 140))
                return self._send(code, json.dumps(resp, default=str),
                                  "application/json")
            else:
                resp = {"error": "not found"}
            err = resp.get("error") if isinstance(resp, dict) else None
            ulog(f"POST {path} {_compact(body, 120)} -> "
                 + (f"ERROR {err}" if err else _compact(resp, 160)))
            self._send(200, json.dumps(resp, default=str), "application/json")
        except BrokenPipeError:
            pass
        except Exception as e:
            try:
                self._send(500, json.dumps({"error": str(e)}), "application/json")
            except Exception:
                pass

    def log_message(self, format, *args):   # noqa: A002 — stdlib signature
        # The poll trio is judged from self.command/self.path: the format
        # string quotes the request line, so parsing it is brittle.
        if self.command == "GET" and self.path.split("?", 1)[0] in POLL_PATHS:
            _poll["n"] += 1
            now = time.monotonic()
            if now - _poll["since"] >= POLL_SUMMARY_S:
                sys.stdout.write("%s polling: %d requests (/api/live, "
                                 "/api/glitch/status, /api/gpus) in %ds\n"
                                 % (datetime.now().strftime("%H:%M:%S"),
                                    _poll["n"], POLL_SUMMARY_S))
                sys.stdout.flush()
                _poll["n"] = 0
                _poll["since"] = now
            return
        sys.stdout.write("%s %s\n" % (datetime.now().strftime("%H:%M:%S"),
                                      format % args))
        sys.stdout.flush()


# ---------------------------------------------------------------- startup
def latest_seed():
    """Seed the live page with the CURRENT card's own newest STABLE dump only —
    another card's dump must never be the page's default face. Card-less,
    or no dump saved under the present card's serial: empty STUB, and the
    UI offers the saved-dumps browser instead. _bundle_dump_dirs walks
    every layout: sn-<serial>/<ts>, bdf-<bdf>/<ts>, plus the historical
    <ts> and <bdf>/<ts> dirs (legacy dumps carry no serial, so they never
    seed — they stay reachable through the browser)."""
    dirs = _bundle_dump_dirs()
    serial = present_card_serial()
    if serial:
        own = [dd for dd in dirs if dump_serial_of(dd) == serial]
        for dd in reversed(own):
            try:
                d = load_dump(dd)
            except Exception:
                continue
            # a disturbed read is history, never the page's default face
            if d.get("read_stable") is not False:
                return d
    return dict(STUB)


def prepare_html():
    """Generate live.html into the state dir (unless --html overrides)."""
    if CFG["html"]:
        return
    CFG["html"] = os.path.join(CFG["state_dir"], "live.html")
    payload = latest_seed()
    payload["live"] = True
    with open(CFG["html"], "w") as f:
        f.write(build_html(payload, live=True))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="ga100vfi-console",
        description="GA100 CMP 170HX fuse surgery console (web GUI + service)")
    ap.add_argument("--bdf", default=None,
                    help="card for the Fuse Explorer live poll "
                         "(default: auto-detected — the only GA100 on the "
                         "host, or the first of several; burns and campaigns "
                         "pick any GA100 at runtime)")
    ap.add_argument("--port", type=int, default=8790)
    ap.add_argument("--listen", default="0.0.0.0",
                    help="bind address (use 127.0.0.1 to keep the console "
                         "host-local; combine with an ssh -L tunnel for "
                         "remote access)")
    ap.add_argument("--poll", type=float, default=1.0,
                    help="server probe interval s")
    ap.add_argument("--state-dir", default=None,
                    help="state dir for dumps + generated live.html")
    ap.add_argument("--html", default=None, help="serve this HTML instead of generating")
    ap.add_argument("--rows", default="0-487")
    ap.add_argument("--ff-buffer", type=int, default=4,
                    help="empty rows between last boot FF and first burn")
    ap.add_argument("--ff-tail-reserve", type=int, default=12,
                    help="rows reserved at the end for reverts/corrections")
    ap.add_argument("--ff-sm-reserve", type=int, default=16,
                    help="rows reserved for re-disabling bad SMs")
    ap.add_argument("--mock", default=None,
                    help="serve a dump.json instead of a real card (testing)")
    ap.add_argument("--rom-dir", default=None,
                    help="default directory for the VBIOS flash ROM picker "
                         "(default: /home/user/nvidia)")
    ap.add_argument("--nvflash-path", default=None,
                    help="nvflash binary override (default: vendored "
                         "host/bin/nvflash, else nvflash from PATH)")
    ap.add_argument("--update-url", default=None,
                    help="self-update remote URL override for "
                         "testing/mirrors; GitHub stays the update source "
                         "of record (default: the GitHub repo in CFG)")
    ap.add_argument("--update-branch", default=None,
                    help="self-update remote branch override (default: "
                         "the CFG branch, main)")
    a = ap.parse_args(argv)

    if a.bdf:
        # An explicit --bdf must name GA100 silicon that is present: an
        # operator typo fails loudly at startup, never silently as a
        # card-less console.
        try:
            fd.require_ga100(a.bdf)
        except ValueError as e:
            print(f"--bdf {a.bdf}: {e} — fix the BDF or omit --bdf to "
                  f"auto-detect", file=sys.stderr)
            return 1
        CFG["bdf"] = a.bdf
    elif a.mock:
        pass  # no hardware needed; keep the default bdf
    else:
        found = fd.find_ga100s()
        if not found:
            # Card-less boot is a supported state (task 21): the poll loop
            # already serves {"error": NO_GA100} and effective_bdf follows
            # a card the moment one appears — exiting here only fed the
            # systemd restart loop on hosts with no GPU.
            CFG["bdf"] = None
            print("warning: no GA100 CMP 170HX present — serving card-less; "
                  "insert a card and the next poll self-detects it "
                  "(or pass --bdf to pin one)", file=sys.stderr, flush=True)
        else:
            CFG["bdf"] = found[0]
        if found and len(found) > 1:
            print(f"multiple GA100s found ({', '.join(found)}); live poll "
                  f"watches {found[0]} — pick any of them for burns in the "
                  f"Target selector", flush=True)

    CFG["mock"] = a.mock
    if a.rom_dir:
        CFG["rom_dir"] = a.rom_dir
    if a.nvflash_path:
        CFG["nvflash_path"] = a.nvflash_path
    if a.update_url:
        CFG["update_url"] = a.update_url
    if a.update_branch:
        CFG["update_branch"] = a.update_branch
    CFG["ff_buffer"] = a.ff_buffer
    CFG["ff_tail_reserve"] = a.ff_tail_reserve
    CFG["ff_sm_reserve"] = a.ff_sm_reserve
    if a.state_dir:
        CFG["state_dir"] = a.state_dir
    if a.html:
        CFG["html"] = a.html
    s, e = (int(x) for x in a.rows.split("-"))
    CFG["rows"] = list(range(s, e + 1))
    os.makedirs(dumps_dir(), exist_ok=True)
    load_campaign_log()
    prepare_html()

    t = threading.Thread(target=poller, args=(a.poll,), daemon=True)
    t.start()

    if not CFG["mock"]:
        # verify the last cold cycle (and retry it if firmware woke the
        # box early) shortly after boot; delayed so the HTTP server is up
        # and the operator's page can show the outcome.
        def _cold_verify_later():
            time.sleep(6)
            try:
                cold_reboot_verify()
            except Exception as e:  # never take the console down
                glog(f"warn: cold-cycle verify failed: {e}")
        threading.Thread(target=_cold_verify_later, daemon=True).start()

    # console.log exists from first boot (122 A3(d)): the support bundle
    # and full report read it; one version/bdf/serial line per start.
    vi0 = version_info()
    try:
        ser0, _src0 = card_serial(CFG["bdf"]) if CFG["bdf"] else (None, None)
    except Exception:
        ser0 = None
    log_console_line(f"console starting: version={vi0['version']} "
                     f"git={vi0['git_sha'] or 'unknown'} "
                     f"bdf={CFG['bdf']} serial={ser0 or 'not-read'}")

    srv = ThreadingHTTPServer((a.listen, a.port), Handler)

    def _sigterm(signum, frame):
        # systemd sends SIGTERM (Restart=always unit); a bare finally would
        # never run — stop the campaign (its finally reverts the VRM), then
        # shut the HTTP server down from a second thread (serve_forever may
        # not be shutdown from its own thread).
        sys.stdout.write("SIGTERM: stopping campaign, reverting VRM, exiting\n")
        sys.stdout.flush()
        glitch_stop.set()

        def _stopper():
            with glitch_lock:
                worker = GLITCH.get("thread")
            if worker and worker.is_alive():
                worker.join(timeout=10.0)
            srv.shutdown()

        threading.Thread(target=_stopper, daemon=True).start()

    signal.signal(signal.SIGTERM, _sigterm)

    print(f"ga100vfi fuse console on {a.listen}:{a.port}  "
          f"bdf={CFG['bdf'] or 'none (card-less)'}  "
          f"html={CFG['html']}  dumps={dumps_dir()}  poll={a.poll}s  "
          f"mock={bool(a.mock)}", flush=True)
    srv.serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
