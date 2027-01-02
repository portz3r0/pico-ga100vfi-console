"""What a support case needs from the computer itself, for the support bundle.

Read only. Every part is collected on its own, so one that fails is named in
the manifest and never stops the rest. Known passwords, wallets and tokens are
masked. VBIOS and InfoROM backups are listed with checksums, not copied.
"""
import glob
import hashlib
import os
import re
import shutil
import subprocess
from datetime import datetime

from . import bar0, syslog

BOOTS = 3                       # this startup and the two before it
LINES = 1500                    # per log
CONFIG = re.compile(r"nvidia|nouveau|ga100|gpu_unlock|vfio|pci-stub", re.I)
ROOM = re.compile(r"\bBAR \d|bridge window|can't (claim|assign)|no space for|"
                  r"AER:|PCIe Bus Error|resource sanity", re.I)
UNITS = ("ga100-fuse-console", "ga100-memory-window", "ga100-overclock")


def mask(text):
    return "\n".join(syslog.mask(line) for line in text.split("\n"))


def run(*cmd, timeout=15):
    """A command and its answer as text; a failure is text too."""
    head = "$ " + " ".join(cmd) + "\n"
    if not shutil.which(cmd[0]):
        return head + "(not installed)\n"
    try:
        p = subprocess.run(cmd, capture_output=True, text=True,
                           errors="replace", timeout=timeout)
    except subprocess.TimeoutExpired:
        return head + "(no answer in time)\n"
    except OSError as e:
        return head + f"({e})\n"
    return head + (p.stdout + p.stderr).rstrip() + "\n"


def show(path):
    try:
        with open(path, errors="replace") as f:
            return f"# {path}\n{f.read(65536).rstrip()}\n"
    except OSError as e:
        return f"# {path}\n({e.strerror})\n"


def computer():
    out = [show("/etc/os-release"), run("uname", "-a"), run("uptime"),
           show("/proc/cmdline"), run("mokutil", "--sb-state")]
    for k in ("sys_vendor", "product_name", "board_vendor", "board_name",
              "bios_version", "bios_date"):
        out.append(show("/sys/class/dmi/id/" + k))
    cpu = re.findall(r"^model name\s*:\s*(.*)$", show("/proc/cpuinfo"), re.M)
    out += [f"processor: {cpu[0] if cpu else 'unknown'}\n",
            run("free", "-h"), run("df", "-h", "/", "/boot"),
            run("lspci", "-nn"), run("lspci", "-tv"), show("/proc/iomem")]
    room = [x for x in run("dmesg").splitlines() if ROOM.search(x)][-300:]
    out.append("# kernel messages about PCI address space and link errors\n"
               + ("\n".join(room) or "(none)") + "\n")
    return "\n".join(out)


def driver():
    out = [run("lsmod"), run("dkms", "status"),
           show("/proc/driver/nvidia/version"),
           show("/proc/driver/nvidia/params")]
    for d in ("/etc/modprobe.d", "/usr/lib/modprobe.d"):
        for p in sorted(glob.glob(d + "/*")):
            text = show(p)
            if CONFIG.search(text):
                out.append(text)
    for u in UNITS:
        out.append(run("systemctl", "status", u, "--no-pager", "--lines=0"))
        out.append(show(f"/etc/systemd/system/{u}.service"))
    for p in sorted(glob.glob("/var/lib/ga100-memory-unlock/*.json")
                    + glob.glob("/var/lib/ga100-overclock/*.json")):
        out.append(show(p))
    for p in sorted(glob.glob("/lib/firmware/nvidia/ga100-console/*")):
        out.append(p + "\n")
    # nvidia-smi loads an absent driver, which would undo an unload
    out.append(run("nvidia-smi", "-q", timeout=30)
               if os.path.isdir("/sys/module/nvidia")
               else "nvidia-smi: not run, the driver is not loaded\n")
    return "\n".join(out)


def crashes(cards, folders=("/var/lib/systemd/pstore", "/sys/fs/pstore")):
    """What the computer kept about a crash: the kernel messages it saved
    while it crashed, hardware errors it reports now, and the error settings
    of the PCIe bridges above each card."""
    out = []
    found = [os.path.join(root, f) for d in folders
             for root, _dirs, names in os.walk(d) for f in names]
    found.sort(key=lambda p: os.path.getmtime(p) if os.path.exists(p) else 0)
    out += [show(p) for p in found[-20:]] or [
        "# saved crash messages\n(none)\n"]
    bad = [x for x in run("dmesg").splitlines()
           if re.search(r"Hardware Error|\bBERT\b|\bGHES\b|\bHEST\b", x)]
    out.append("# hardware errors in the kernel messages\n"
               + ("\n".join(bad[-300:]) or "(none)") + "\n")
    for bdf in cards:
        for bridge in bar0.bridges(bdf):
            out.append(run("lspci", "-vvv", "-s", bridge))
    return "\n".join(out)


NAMES = {3: "ERROR", 4: "WARN"}


def as_text(r):
    """Oldest first, the way log files read."""
    if r.get("error") or not r["lines"]:
        return (r.get("error") or r.get("note") or "(nothing found)") + "\n"
    out = [r["note"]] if r.get("note") else []
    if r["more"] or r["late"]:
        out.append("(older messages are left out)")
    for x in reversed(r["lines"]):
        lv = "-" if x["level"] is None else NAMES.get(max(x["level"], 3),
                                                      "INFO")
        n = f" ({x['times']} times)" if x.get("times") else ""
        out.append(f"{x['when']} {lv:5} {x['from']}: {x['text']}{n}")
    return "\n".join(out) + "\n"


def logs(cards):
    """{file name: function} for this startup and the ones before it."""
    out = {}
    have = {b["n"] for b in syslog.boots()} if shutil.which("journalctl") \
        else {0}
    for n in range(BOOTS):
        if -n not in have:
            continue
        name = "this-startup" if n == 0 else f"{n}-startup" \
            + ("s" if n > 1 else "") + "-ago"
        for what, level, source in (("warnings", 4, "all"),
                                    ("gpu-and-driver", 7, "gpu"),
                                    ("console", 7, "console")):
            out[f"system-log/{name}-{what}.txt"] = (
                lambda lv=level, so=source, b=-n: as_text(
                    syslog.read(lv, so, b, "", LINES, cards)))
    return out


def files(state_dir):
    """Every file of the state folder; backups with their checksums."""
    out = []
    for root, dirs, names in os.walk(state_dir):
        dirs.sort()
        for f in sorted(names):
            p = os.path.join(root, f)
            try:
                st = os.stat(p)
                extra = ""
                if "-backups" in root and st.st_size <= 8 << 20:
                    with open(p, "rb") as h:
                        extra = " sha256 " + hashlib.sha256(
                            h.read()).hexdigest()
            except OSError as e:
                out.append(f"{os.path.relpath(p, state_dir)} ({e.strerror})")
                continue
            t = datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M")
            out.append(f"{t} {st.st_size:>10} "
                       f"{os.path.relpath(p, state_dir)}{extra}")
    return "\n".join(out) + "\n"
