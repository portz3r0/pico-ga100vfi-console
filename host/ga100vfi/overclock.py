#!/usr/bin/env python3
"""Overclocking for GA100 cards: ROM overrides, core, power and memory clock.

ROM overrides are small records the NVIDIA driver applies to its own copy of
the VBIOS while loading. Nothing is flashed. They open the core offset range
and widen the power limit range. Each record names the VBIOS version it is
for, and the driver ignores it on any other.

The memory clock is a PLL in the card. The card accepts a new value only when
its write lock is open; the overrides do not open it.

Standard library only: the startup job runs a plain copy of this file.

Memory clock sequence after hbm_mclk.c from 170tune (MIT, cachenetics).
"""
import argparse
import contextlib
import ctypes as C
import glob
import json
import mmap
import os
import re
import shutil
import struct
import subprocess
import sys
import time

# VBIOS version -> records, in the order the driver must apply them: power
# range, checksum, core offset range, checksum, idle state, checksum.
RECORDS = {
    "92.00.A0.00.03": [
        "9200a000032d0c04000ca0860100e0930400e0930400",
        "9200a00003ff23040001f4",
        "9200a00003671d04000418fce803",
        "9200a00003ff23040001f5",
        "9200a000032beb030041070803ff00850287806001480387805101e805e8057a015703870059011b001bc006001b03878042011c021c0287001b001bc00600040004000100df0287802401",
        "9200a00003ff2304000186"],
}
# The board entry of the VBIOS power table (BIT 'P' pointer 0x2c, format as in
# the Linux nouveau driver, power_budget.c) holds the lowest, default and
# highest limit in mW. The records above keep the highest at 300 W. A higher
# choice changes only that value, and the checksum bytes so the sum still fits.
# The table's other limits (slot, power inputs, 378 W) are left alone.
POWER_STOCK, POWER_CHOICES = 300, (300, 325, 350)
CHECKSUM_AT = "ff230400"
MIN_DRIVER = 615            # older NVIDIA drivers ignore the records
OPTION_MAX = 1024           # Linux refuses a longer module option
FW_NAME = "ga100-console"
FW_DIR = "/lib/firmware/nvidia/" + FW_NAME
CONF = "/etc/modprobe.d/ga100-console-overrides.conf"
OPTION = "NVreg_RegistryBinaryFilePerDevice"
HOOK = "/etc/initramfs-tools/hooks/ga100-console-overrides"
DRACUT = "/etc/dracut.conf.d/ga100-console-overrides.conf"
UNIT = "ga100-overclock.service"
UNIT_PATH = "/etc/systemd/system/" + UNIT
SCRIPT_PATH = "/usr/local/sbin/ga100-overclock"
STATE = "/var/lib/ga100-overclock"
PCI = "/sys/bus/pci/devices"

MAX_OFFSET = 450            # cards are reported to crash above this
MIN_CLOCK = 210
CLOCK_DIR = "/run/ga100-memory-clock"    # read by nvidia-smi, see memunlock
MHZ = 27                    # memory clock = multiplier x 27 MHz
MAX_MULT = 80
PLL_LOCK, PLL_CFG, PLL_COEFF = 0x903C7C, 0x903C90, 0x903C98
PLL_COEFF_ALL, PRI_FENCE = 0x98BC98, 0x1211FC
PARTS, PART_STEP = 24, 0x4000       # the PLL addresses above are partition 0


class OcError(Exception):
    """A message meant for the reader."""


def _read(path, default=""):
    try:
        with open(path) as f:
            return f.read()
    except OSError:
        return default


def _write(path, data, mode=0o644):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".new"
    with open(tmp, "wb") as f:
        f.write(data if isinstance(data, bytes) else data.encode())
        f.flush()
        os.fsync(f.fileno())
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def _run(args, timeout=60):
    try:
        r = subprocess.run(args, capture_output=True, text=True,
                           timeout=timeout)
        return r.returncode, r.stdout + r.stderr
    except (OSError, subprocess.TimeoutExpired) as e:
        return -1, str(e)


# ---- NVML ----

class _Offset(C.Structure):
    _fields_ = [("version", C.c_uint), ("type", C.c_uint),
                ("pstate", C.c_uint), ("cur", C.c_int), ("min", C.c_int),
                ("max", C.c_int)]


class Nvml:
    """The few driver calls needed, each checked."""

    def __init__(self):
        # opening NVML without the driver would make it load the driver
        if not os.path.exists("/sys/module/nvidia"):
            raise OcError("the NVIDIA driver is not loaded")
        try:
            self.l = C.CDLL("libnvidia-ml.so.1")
        except OSError:
            raise OcError("the NVIDIA driver library is not installed")
        self.ck(self.l.nvmlInit_v2(), "start")

    def ck(self, rc, what):
        if rc:
            self.l.nvmlErrorString.restype = C.c_char_p
            raise OcError(f"the driver refused to {what}: "
                          + self.l.nvmlErrorString(rc).decode())

    def close(self):
        self.l.nvmlShutdown()

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()

    def card(self, bdf):
        h = C.c_void_p()
        self.ck(self.l.nvmlDeviceGetHandleByPciBusId_v2(
            bdf.encode(), C.byref(h)), f"open card {bdf}")
        return h

    def text(self, h, name):
        b = C.create_string_buffer(96)
        return "" if getattr(self.l, name)(h, b, 96) else b.value.decode()

    def driver(self):
        b = C.create_string_buffer(96)
        return "" if self.l.nvmlSystemGetDriverVersion(b, 96) \
            else b.value.decode()

    def num(self, h, name, *args):
        v = C.c_uint()
        return None if getattr(self.l, name)(h, *args, C.byref(v)) else v.value

    def offset(self, h):
        o = _Offset(C.sizeof(_Offset) | 1 << 24, 0, 0)
        if self.l.nvmlDeviceGetClockOffsets(h, C.byref(o)):
            return None
        return {"cur": o.cur, "min": o.min, "max": o.max}

    def set_offset(self, h, mhz):
        o = _Offset(C.sizeof(_Offset) | 1 << 24, 0, 0, mhz)
        self.ck(self.l.nvmlDeviceSetClockOffsets(h, C.byref(o)),
                "set the core offset")
        got = self.offset(h)
        if not got or got["cur"] != mhz:
            raise OcError("the driver accepted the core offset but did not "
                          "apply it")

    def power_range(self, h):
        a, b = C.c_uint(), C.c_uint()
        if self.l.nvmlDeviceGetPowerManagementLimitConstraints(
                h, C.byref(a), C.byref(b)):
            return None
        return [a.value // 1000, b.value // 1000]

    def set_power(self, h, watts):
        self.ck(self.l.nvmlDeviceSetPowerManagementLimit(h, watts * 1000),
                "set the power limit")
        if self.num(h, "nvmlDeviceGetPowerManagementLimit") != watts * 1000:
            raise OcError("the power limit did not change")

    def set_clock(self, h, mhz):
        if mhz:
            self.ck(self.l.nvmlDeviceSetGpuLockedClocks(h, MIN_CLOCK, mhz),
                    "limit the core clock")
        else:
            self.ck(self.l.nvmlDeviceResetGpuLockedClocks(h),
                    "reset the core clock")


# ---- memory clock ----

@contextlib.contextmanager
def _regs(bdf, write=False):
    fd = os.open(f"{PCI}/{bdf}/resource0",
                 (os.O_RDWR if write else os.O_RDONLY) | os.O_SYNC)
    try:
        m = mmap.mmap(fd, 16 << 20, mmap.MAP_SHARED, mmap.PROT_READ
                      | (mmap.PROT_WRITE if write else 0))
    finally:
        os.close(fd)
    try:
        yield (lambda o: struct.unpack_from("<I", m, o)[0],
               lambda o, v: struct.pack_into("<I", m, o, v))
    finally:
        m.close()


def _open(lock):
    """All ones is a fully open lock, not a failed read."""
    return lock & 0xFFF00000 != 0xBAD00000 and bool(lock & 0x10)


def _bad(v):
    return v in (0, 0xFFFFFFFF) or v & 0xFFF00000 == 0xBAD00000


def _pll(rd):
    """Lock, config and multiplier address of the first memory partition in
    use. Any partition can be switched off, 0 too, and then reads as an error;
    all partitions run at one clock."""
    at = next((i * PART_STEP for i in range(PARTS)
               if not _bad(rd(PLL_COEFF + i * PART_STEP))), 0)
    return PLL_LOCK + at, PLL_CFG + at, PLL_COEFF + at


def memory_clock(bdf):
    with _regs(bdf) as (rd, _w):
        lock, cfg, coeff = map(rd, _pll(rd))
    if _bad(coeff):
        return None
    mult = coeff >> 8 & 0xFF
    return {"mult": mult, "mhz": mult * MHZ, "stable": bool(cfg & 0x20),
            "writable": _open(lock)}


def note_memory_clock(bdf, mem):
    """Leave the clock where nvidia-smi can find it without root."""
    p = f"{CLOCK_DIR}/{bdf}"
    want = f"{mem['mhz']}\n" if mem and mem["stable"] else ""
    with contextlib.suppress(OSError):
        if want and _read(p) != want:
            _write(p, want)
        elif not want:
            os.remove(p)


def set_memory_clock(bdf, mult):
    try:
        _set_memory_clock(bdf, mult)
    finally:
        with contextlib.suppress(OSError):
            note_memory_clock(bdf, memory_clock(bdf))


def _set_memory_clock(bdf, mult):
    """Set the multiplier on every memory controller; put the old value back
    when the clock does not settle."""
    if not 30 <= mult <= MAX_MULT:
        raise OcError("this memory clock is outside the supported range")
    with _regs(bdf, True) as (rd, wr):
        a_lock, a_cfg, a_coeff = _pll(rd)
        lock, old = rd(a_lock), rd(a_coeff)
        if not _open(lock):
            raise OcError("the card's memory clock is write-protected")
        if _bad(old):
            raise OcError("the memory clock could not be read")

        def put(v):
            wr(PLL_COEFF_ALL, v)
            wr(PRI_FENCE, 0)
            for _ in range(500):
                rd(a_cfg)
            end = time.monotonic() + 0.5
            while time.monotonic() < end:
                c = rd(a_cfg)
                if c != 0xFFFFFFFF and c & 0x20:
                    return rd(a_coeff) == v
            return False
        if not put(old & ~0xFF00 | mult << 8):
            back = put(old)
            raise OcError(f"the memory clock did not settle at {mult * MHZ} "
                          "MHz; " + ("the previous clock is back" if back else
                                     "do a cold restart"))


MEMTEST = r"""
import ctypes as C,sys
l=C.CDLL('libcuda.so.1'); same=C.CDLL(None).memcmp; same.argtypes=[C.c_void_p,C.c_void_p,C.c_size_t]
def k(r):
    if r: print('CUDA error',r); sys.exit(3)
d=C.c_int(); x=C.c_void_p(); k(l.cuInit(0)); k(l.cuDeviceGetByPCIBusId(C.byref(d),sys.argv[1].encode()))
k(l.cuCtxCreate_v2(C.byref(x),0,d)); S=256<<20; blocks=[]
while True:
    p=C.c_uint64()
    if l.cuMemAlloc_v2(C.byref(p),C.c_size_t(S)): break
    blocks.append(p.value)
if not blocks: print('no free memory'); sys.exit(3)
h=C.c_void_p(); k(l.cuMemAllocHost_v2(C.byref(h),C.c_size_t(S))); bad=0
for n in range(int(sys.argv[2])):
    pat=lambda i:((0x9E3779B9*(i+1))^(0xFFFFFFFF if n%2 else 0)^(n*0x01010101))&0xFFFFFFFF
    for i,p in enumerate(blocks): k(l.cuMemsetD32_v2(C.c_uint64(p),C.c_uint(pat(i)),C.c_size_t(S//4)))
    for i,p in enumerate(blocks):
        k(l.cuMemcpyDtoH_v2(h,C.c_uint64(p),C.c_size_t(S)))
        bad+=C.c_uint32.from_address(h.value).value!=pat(i) or same(h.value,h.value+4,S-4)!=0
print(len(blocks)/4,bad); sys.exit(2 if bad else 0)
"""


def memory_test(bdf, sweeps):
    """(ok, text). Writes and reads back all free memory, sweeps times."""
    rc, out = _run([sys.executable, "-c", MEMTEST, bdf, str(sweeps)],
                   60 + 90 * sweeps)
    if rc == 0:
        return True, f"{out.split()[0]} GB tested {sweeps} times, no errors"
    if rc == 2:
        return False, "the memory test found wrong data"
    return False, "the memory test could not finish: " + out.strip()[-200:]


# ---- ROM overrides ----

def driver_records():
    """The override option the loaded driver is using, as text."""
    m = re.search(r'RegistryBinaryFilePerDevice: "(.*)"',
                  _read("/proc/driver/nvidia/params"))
    return m.group(1) if m else ""


def records(rom, watts=POWER_STOCK):
    """The records for one VBIOS with this highest power limit."""
    out = [bytearray.fromhex(h) for h in RECORDS[rom]]
    top = struct.pack("<I", watts * 1000)
    change = sum(top) - sum(out[0][-4:])
    out[0][-4:] = top
    for r in out:
        if r[5:9].hex() == CHECKSUM_AT:
            r[-1] = (r[-1] - change) & 0xFF
    return [bytes(r) for r in out]


def record_name(rom, watts, i):
    """Short, because every card's names share one length-limited option. The
    limit is in the name so the loaded driver shows which one it was given."""
    return f"{rom.split('.')[2]}{watts}{i}.bin"


def option_text(cards, watts=POWER_STOCK):
    """cards: {bdf: vbios}. One mapping per card, all in a single option."""
    out = ""
    for bdf, rom in sorted(cards.items()):
        out += f"pci={bdf};" + "".join(
            f"romOverride{i:02X}={FW_NAME}/{record_name(rom, watts, i)};"
            for i in range(len(RECORDS[rom])))
    return out


def power_choice(text, bdf):
    """The highest power limit the records in an option text give a card.
    Files from before release 2.1 have no number and mean 300 W."""
    m = re.search(rf"pci={re.escape(bdf)};romOverride00=[^;]*/([^;/]+);", text)
    if not m:
        return None
    n = re.fullmatch(r"\w\w(\d{3})0\.bin", m.group(1))
    return int(n.group(1)) if n else POWER_STOCK


def other_option():
    """A file, not ours, that already sets the same driver option."""
    for p in sorted(glob.glob("/etc/modprobe.d/*.conf")
                    + glob.glob("/usr/lib/modprobe.d/*.conf")):
        if p != CONF and re.search(r"^\s*options\s+nvidia\s.*" + OPTION,
                                   _read(p), re.M):
            return p
    return None


def driver_too_old(version):
    """True when this driver ignores the overrides. A version that cannot be
    read is not called too old."""
    m = re.match(r"(\d+)\.", version or "")
    return bool(m) and int(m.group(1)) < MIN_DRIVER


def installed_for():
    return re.findall(r"pci=([0-9a-fA-F:.]+);", _read(CONF))


def _image_list():
    """The names of the files in the startup image, None when unreadable."""
    img = "/boot/initrd.img-" + os.uname().release
    for tool, args in (("lsinitramfs", [img]), ("lsinitrd", [])):
        if shutil.which(tool):
            rc, out = _run([tool, *args], 120)
            if rc == 0:
                return out
    return None


def _early_driver():
    """True when the startup image carries the NVIDIA driver, None when it
    cannot be told."""
    out = _image_list()
    return None if out is None else "/nvidia.ko" in out


def _rebuild_image():
    """Refresh the startup image. Returns None or an error text."""
    if shutil.which("update-initramfs"):
        cmd = ["update-initramfs", "-u"]
    elif shutil.which("dracut"):
        cmd = ["dracut", "--force"]
    elif shutil.which("mkinitcpio"):
        cmd = ["mkinitcpio", "-P"]
    else:
        return "no tool to rebuild the startup image was found"
    rc, out = _run(cmd, 900)
    return None if rc == 0 else "the startup image was not rebuilt: " \
        + out.strip()[-300:]


def sync_image(path, present):
    """Carry a change of one modprobe.d file into the startup image. Many
    systems load the driver from there, before the disk is read, so the file
    alone does nothing. Returns None or an error text."""
    def has(out):
        return path.strip("/") in out
    out = _image_list()
    if out is not None and "/nvidia.ko" not in out and not has(out):
        return None             # the driver loads later, from the disk
    err = _rebuild_image()
    if err:
        return err
    out = _image_list()
    if out is not None and has(out) != present and \
            ("/nvidia.ko" in out or not present):
        return "the startup image was rebuilt but did not take the change"
    return None


def install(cards, log=lambda m: None, watts=POWER_STOCK):
    """Install the overrides for {bdf: vbios}. They apply when the driver
    next loads. Any failure puts the previous files back."""
    if watts not in POWER_CHOICES:
        raise OcError("the highest power limit must be one of "
                      + ", ".join(map(str, POWER_CHOICES)) + " W")
    cards = {b: r for b, r in cards.items() if r in RECORDS}
    if not cards:
        raise OcError("no card here has a VBIOS these overrides are made for")
    other = other_option()
    if other:
        raise OcError(f"{other} already sets this driver option; remove that "
                      "line first")
    option = option_text(cards, watts)
    if len(option) > OPTION_MAX:
        raise OcError(f"{len(cards)} cards are too many for one driver "
                      "option; nothing was changed")
    before = _read(CONF, None)
    early = _early_driver()
    try:
        for rom in set(cards.values()):
            for i, r in enumerate(records(rom, watts)):
                _write(f"{FW_DIR}/{record_name(rom, watts, i)}", r)
        _write(CONF, "# written by the fuse console; remove it there\n"
               f'options nvidia {OPTION}="{option}"\n')
        if early is not False:
            if os.path.isdir("/etc/initramfs-tools/hooks"):
                _write(HOOK, '#!/bin/sh\n[ "$1" = prereqs ] && exit 0\n'
                       ". /usr/share/initramfs-tools/hook-functions\n"
                       f'mkdir -p "$DESTDIR{FW_DIR}"\n'
                       f'cp {FW_DIR}/*.bin "$DESTDIR{FW_DIR}/"\n', 0o755)
            if os.path.isdir("/etc/dracut.conf.d"):
                # only the files kept below; dracut reports missing ones
                files = " ".join(p for p in sorted(glob.glob(FW_DIR + "/*.bin"))
                                 if os.path.basename(p) in option)
                _write(DRACUT, f'install_items+=" {files} {CONF} "\n')
            log("Rebuilding the startup image. This can take a few minutes.")
            err = _rebuild_image()
            if err and early:
                raise OcError(err)
    except (OSError, OcError) as e:
        if before is None:
            _remove_files()
        else:
            _write(CONF, before)
        if early is not False:
            _rebuild_image()
        raise e if isinstance(e, OcError) else OcError(str(e))
    for p in glob.glob(FW_DIR + "/*.bin"):      # from an earlier choice
        if os.path.basename(p) not in option:
            with contextlib.suppress(OSError):
                os.remove(p)
    return sorted(cards)


def _remove_files():
    for p in (CONF, HOOK, DRACUT):
        with contextlib.suppress(FileNotFoundError):
            os.remove(p)
    shutil.rmtree(FW_DIR, ignore_errors=True)


def remove(log=lambda m: None):
    early = os.path.exists(HOOK) or os.path.exists(DRACUT)
    _remove_files()
    if early:
        log("Rebuilding the startup image. This can take a few minutes.")
        err = _rebuild_image()
        if err:
            raise OcError(err)


# ---- one card ----



def read_card(nv, bdf):
    h = nv.card(bdf)
    rom = nv.text(h, "nvmlDeviceGetVbiosVersion")
    out = {"bdf": bdf, "name": nv.text(h, "nvmlDeviceGetName"),
           "serial": nv.text(h, "nvmlDeviceGetSerial"), "vbios": rom,
           "supported": rom in RECORDS, "offset": nv.offset(h),
           "driver": nv.driver(),
           "power_range": nv.power_range(h),
           "core_max": nv.num(h, "nvmlDeviceGetMaxClockInfo", 1),
           "core": nv.num(h, "nvmlDeviceGetClockInfo", 1),
           "temp": nv.num(h, "nvmlDeviceGetTemperature", 0)}
    p = nv.num(h, "nvmlDeviceGetPerformanceState")
    out["pstate"] = f"P{p}" if p is not None and p < 16 else None
    for k, f in (("power", "nvmlDeviceGetPowerUsage"),
                 ("power_limit", "nvmlDeviceGetPowerManagementLimit"),
                 ("power_default",
                  "nvmlDeviceGetPowerManagementDefaultLimit")):
        v = nv.num(h, f)
        out[k] = None if v is None else round(v / 1000)
    stock = nv.num(h, "nvmlDeviceGetMaxClockInfo", 2)
    out["mem_stock"] = round(stock / MHZ) if stock else None
    try:
        out["mem"] = memory_clock(bdf)
    except (OSError, ValueError):
        out["mem"] = None
    out["driver_old"] = driver_too_old(out["driver"])
    # active is judged by what the driver now allows, not by the files
    o = out["offset"]
    out["overrides"] = ("on" if o and o["max"] > 0 else
                        "waiting" if bdf in installed_for() else "off")
    want = power_choice(_read(CONF), bdf)
    given = power_choice(driver_records(), bdf)
    top = (out["power_range"] or [0, 0])[1]
    out["power_top"] = want
    if out["overrides"] == "on" and want and given and want != given:
        out["overrides"] = "waiting"
    out["power_refused"] = bool(out["overrides"] == "on" and given
                                and top < given)
    return out


def check_core(card, offset, clock, power):
    o, p = card["offset"], card["power_range"]
    if offset and not (o and o["max"] > 0):
        raise OcError("the core offset needs the ROM overrides first")
    if not 0 <= offset <= min(MAX_OFFSET, o["max"] if o else 0):
        raise OcError(f"the core offset must be 0 to {MAX_OFFSET} MHz")
    # the driver's highest clock moves with the offset now in use
    now = card["core_max"] or 1410
    top = max(now, now - (o["cur"] if o else 0) + offset)
    if clock and not MIN_CLOCK <= clock <= top:
        raise OcError(f"the highest core clock must be {MIN_CLOCK} to "
                      f"{top} MHz with this offset")
    if p and not p[0] <= power <= p[1]:
        raise OcError(f"the power limit must be {p[0]} to {p[1]} W")


def apply_core(nv, bdf, offset, clock, power):
    """Clock limit and power first, then the offset; a refused offset puts
    the old one back. A clock limit that needs the new offset is set to
    today's highest first and raised once the offset is on."""
    card = read_card(nv, bdf)
    check_core(card, offset, clock, power)
    h = nv.card(bdf)
    now = card["core_max"] or 1410
    nv.set_clock(h, min(clock, now))
    nv.set_power(h, power)
    if card["offset"] and card["offset"]["cur"] != offset:
        try:
            nv.set_offset(h, offset)
        except OcError:
            with contextlib.suppress(OcError):
                nv.set_offset(h, card["offset"]["cur"])
            raise
    if clock > now:
        nv.set_clock(h, clock)


def reset_core(nv, bdf):
    card = read_card(nv, bdf)
    apply_core(nv, bdf, 0, 0, card["power_default"]
               or card["power_range"][1])


def tune_memory(nv, bdf, mult, sweeps, log=lambda m: None):
    """Raise the memory clock one step at a time with a full memory test at
    each. Any error returns the card to its normal clock. A lower clock is
    set directly, without a test."""
    card = read_card(nv, bdf)
    stock, mem = card["mem_stock"], card["mem"]
    if not mem or not stock:
        raise OcError("the memory clock could not be read")
    if not mem["writable"]:
        raise OcError("the card's memory clock is write-protected")
    if not stock <= mult <= MAX_MULT:
        raise OcError(f"the memory clock must be {stock * MHZ} to "
                      f"{MAX_MULT * MHZ} MHz")
    if mult < mem["mult"]:
        set_memory_clock(bdf, mult)
        log(f"Lowered from {mem['mult'] * MHZ} to {mult * MHZ} MHz")
        return
    h = nv.card(bdf)

    def errors():
        t = 0
        for kind in (0, 1):
            v = C.c_ulonglong()
            if nv.l.nvmlDeviceGetTotalEccErrors(h, kind, 0, C.byref(v)) == 0:
                t += v.value
        return t
    here = min(mem["mult"], mult)
    steps = list(range(max(here, stock), mult, 2)) + [mult]
    try:
        for m in steps:
            log(f"Testing {m * MHZ} MHz")
            before = errors()
            set_memory_clock(bdf, m)
            ok, text = memory_test(bdf, sweeps if m == mult else 1)
            if ok and errors() > before:
                ok, text = False, "the card had to correct memory errors"
            if not ok:
                raise OcError(f"{m * MHZ} MHz failed: {text}")
            log(f"{m * MHZ} MHz passed: {text}")
    except (OcError, OSError) as e:
        try:
            set_memory_clock(bdf, stock)
            tail = "The normal memory clock is back."
        except (OcError, OSError):
            tail = "The normal clock could not be restored; do a cold restart."
        raise OcError(f"{e}. {tail}")


# ---- startup job ----

def saved():
    try:
        return json.loads(_read(f"{STATE}/startup.json") or "{}")
    except ValueError:
        return {}


def startup_set(serial, settings):
    """Save (or with None, forget) what a card gets at startup."""
    d = saved()
    d.pop(serial, None)
    if settings:
        d[serial] = settings
    _write(f"{STATE}/startup.json", json.dumps(d, indent=1))
    with contextlib.suppress(FileNotFoundError):
        os.remove(f"{STATE}/trying")
    if not d:
        _run(["systemctl", "disable", UNIT])
        for p in (UNIT_PATH, SCRIPT_PATH):
            with contextlib.suppress(FileNotFoundError):
                os.remove(p)
        _run(["systemctl", "daemon-reload"])
        return
    if not os.path.isdir("/run/systemd/system"):
        raise OcError("this computer does not use systemd, so settings "
                      "cannot be applied at startup")
    _write(SCRIPT_PATH, _read(os.path.abspath(__file__)), 0o755)
    py = shutil.which("python3", path="/usr/bin:/usr/local/bin:/bin") \
        or sys.executable
    _write(UNIT_PATH, f"""[Unit]
Description=Apply saved GA100 overclock settings
After=ga100-memory-window.service nvidia-persistenced.service

[Service]
Type=simple
ExecStart={py} {SCRIPT_PATH} --startup

[Install]
WantedBy=multi-user.target
""")
    for a in (["daemon-reload"], ["enable", UNIT]):
        rc, out = _run(["systemctl", *a])
        if rc:
            raise OcError("systemd did not accept the startup job: "
                          + out.strip()[-200:])


def startup():
    """Apply saved settings once. If the computer went down within two
    minutes of the last try, do not try again until the user saves anew."""
    flag = f"{STATE}/trying"
    if os.path.exists(flag):
        print("the last startup did not finish with these settings; skipped")
        return 1
    want = saved()
    if not want:
        return 0
    nv, end = None, time.monotonic() + 90
    while nv is None:
        try:
            nv = Nvml()
        except OcError as e:
            if time.monotonic() > end:
                print(e)
                return 1
            time.sleep(3)
    _write(flag, time.strftime("%F %T"))
    os.sync()
    rc = 0
    with nv:
        for dev in sorted(glob.glob(PCI + "/*")):
            if _read(f"{dev}/vendor").strip() != "0x10de" \
                    or not os.path.exists(f"{dev}/driver"):
                continue
            bdf = os.path.basename(dev)
            try:
                card = read_card(nv, bdf)
                s = want.get(card["serial"])
                if not s:
                    continue
                apply_core(nv, bdf, s["offset"], s["clock"], s["power"])
                if s.get("mult") and card["mem"] \
                        and card["mem"]["mult"] != s["mult"]:
                    set_memory_clock(bdf, s["mult"])
                print(f"{bdf}: saved settings applied")
            except (OcError, OSError) as e:
                rc = 1
                print(f"{bdf}: {e}")
    time.sleep(120)
    os.remove(flag)
    return rc


def main():
    ap = argparse.ArgumentParser(description="GA100 overclock settings")
    ap.add_argument("--startup", action="store_true",
                    help="apply the saved settings")
    if ap.parse_args().startup:
        return startup()
    with Nvml() as nv:
        for dev in sorted(glob.glob(PCI + "/*")):
            if _read(f"{dev}/vendor").strip() == "0x10de" \
                    and os.path.exists(f"{dev}/driver"):
                print(json.dumps(read_card(nv, os.path.basename(dev))))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except OcError as err:
        sys.exit(str(err))
