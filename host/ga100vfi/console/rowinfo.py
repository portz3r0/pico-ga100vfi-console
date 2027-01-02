"""What a burned fuse row does, in plain words. Pure: rows and words in, text
out. Says only what the word itself holds; an unknown word gets no text."""
from __future__ import annotations

from . import ga100_ff as ff

TITLES = {
    "sms": "Compute cores", "vram": "Memory", "pcie": "PCIe speed", "ss_override": "Compute override",
    "devid": "A100 device ID", "ecc": "ECC memory", "nvdec": "Video decode", "nvjpg": "JPEG decode",
    "ofa": "Optical flow", "mig": "MIG", "nvlink": "NVLink", "sm_speed": "Instruction speed",
    "p2p": "P2P between cards", "vgx": "vGPU", "opengl": "OpenGL",
}
COLUMN_TEXT = {
    "OPT_ECC_EN": "Error correction can be turned on",
    "OPT_ROW_REMAPPER_EN": "Bad memory rows can be swapped for spare ones",
    "OPT_SM_TTU_EN_CONTROL": "Damaged data is marked, so it is not used unnoticed",
    "OPT_SM_SPEED_SELECT_DP_CONTROL": "Speed limit on double precision removed",
    "OPT_OPENGL_EN": "OpenGL switch on",
    "OPT_VGX_EN": "vGPU switch on",
}
COLUMN_OWNER = {s.name: name for name, specs in ff.COLUMN_FEATURES.items() for s in specs}
STARTUP = {
    ff.SS0_ADDR: ("ss_override", "Full compute speed at every startup, part 1"),
    ff.SS1_ADDR: ("ss_override", "Full compute speed at every startup, part 2"),
    ff.P2P_PLM: ("p2p", "Cards may send data straight to each other"),
}
PCIE = {"gen3": "Gen3", "gen4": "Gen4", "boot_gen23": "Gen2 and Gen3 at startup",
        "boot_gen3": "Gen3 at startup"}
GEN3 = ff.FuseField("gen3", 2, 39 * 16 + ff.GEN3_BIT, 1, 0)


def _span(nums):
    """[0,1,2,5] -> '0-2 and 5'"""
    runs = []
    for n in sorted(set(nums)):
        if runs and n == runs[-1][1] + 1:
            runs[-1][1] = n
        else:
            runs.append([n, n])
    out = [str(a) if a == b else f"{a}-{b}" for a, b in runs]
    return out[0] if len(out) == 1 else ", ".join(out[:-1]) + " and " + out[-1]


def _units(label, unit, every, off):
    """One sentence for a mask in which a set bit means switched off."""
    many = "s" if len(every) > 1 else ""
    head = f"{label} {unit}{many} {_span(every)}"
    if not off:
        return head + ": on"
    if set(off) == set(every):
        return head + ": off"
    stay = "stays" if len(set(off)) == 1 else "stay"
    return f"{head}: on, except {_span(off)}, which {stay} off"


def _chain(word):
    """[(feature, released, text)] for one record of the fuse list."""
    chain, block, data = word & 31, (word >> 6) & 1023, word >> 16
    got = {}
    for spec in (*ff.FIELDS.values(), GEN3):
        if spec.chain != chain:
            continue
        here = [i for i in range(spec.width) if (spec.start + i) // 16 == block]
        if here:
            got[spec.name] = {i: data >> ((spec.start + i) % 16) & 1 for i in here}
    out = []

    def add(feature, released, text):
        out.append((feature, released, text))

    if "gpc" in got:
        off = [i for i, v in got["gpc"].items() if v]
        add("sms", len(off) < len(got["gpc"]), _units("Core", "group", list(got["gpc"]), off))
    for stem, label in (("tpc", "Core pairs in"), ("reconfig", "Second lock on core pairs in")):
        groups = {int(n[len(stem):]): v for n, v in got.items() if n.startswith(stem)}
        if not groups:
            continue
        many = "s" if len(groups) > 1 else ""
        head = f"{label} group{many} {_span(groups)}"
        off = {g: [i for i, v in bits.items() if v] for g, bits in groups.items()}
        off = {g: b for g, b in off.items() if b}
        good, bad = ("on", "off") if stem == "tpc" else ("released", "locked")
        if not off:
            add("sms", True, f"{head}: {good}")
        elif all(len(off.get(g, ())) == len(bits) for g, bits in groups.items()):
            add("sms", False, f"{head}: {bad}")
        else:
            add("sms", True, f"{head}: {good}, except " + "; ".join(
                f"pair{'s' if len(b) > 1 else ''} {_span(b)} of group {g}" for g, b in off.items()))
    if "pes" in got:
        off = [i // 3 for i, v in got["pes"].items() if v]
        every = sorted({i // 3 for i in got["pes"]})
        add("sms", len(off) < len(got["pes"]), _units("Shared core units in", "group", every, off))
    if "fbp" in got:
        off = [i for i, v in got["fbp"].items() if v]
        add("vram", len(off) < len(got["fbp"]), _units("Memory", "group", list(got["fbp"]), off))
    for name, label in (("fbpa", "Memory controllers of"), ("fbio", "Memory connections of"),
                        ("rop", "Memory cache of")):
        if name in got:
            off = [i // 2 for i, v in got[name].items() if v]
            every = sorted({i // 2 for i in got[name]})
            add("vram", len(off) < len(got[name]), _units(label, "group", every, off))
    for name, feature, one, more in (
            ("nvdec", "nvdec", "video decoder", "video decoders"), ("nvjpg", "nvjpg", "JPEG decoder", "JPEG decoders"),
            ("nvlink", "nvlink", "NVLink group", "NVLink groups"), ("ofa", "ofa", "optical flow unit", "optical flow units"),
            ("sys_pipe", "mig", "MIG pipe", "MIG pipes")):
        if name in got:
            n, on = len(got[name]), sum(not v for v in got[name].values())
            add(feature, on > 0, f"{on} of {n} {one if n == 1 else more} on")
    limits = [PCIE[n] for n in PCIE if n in got and not any(got[n].values())]
    kept = [PCIE[n] for n in PCIE if n in got and any(got[n].values())]
    if "boot_gen23" in got and PCIE["boot_gen23"] in limits and PCIE["boot_gen3"] in limits:
        limits.remove(PCIE["boot_gen3"])        # the first names it already
    if limits:
        add("pcie", True, "Speed limit removed: " + ", ".join(limits))
    if kept:
        add("pcie", False, "Speed limit kept: " + ", ".join(kept))
    for name, label in (("devida", "First"), ("devidb", "Second")):
        if name in got and len(got[name]) >= 15:
            dev = (data >> 1) & 0x7FFF     # both IDs start at bit 1 of a block
            a100 = dev == ff.A100_DEVICE
            add("devid", a100, f"{label} device ID: {dev:04x}" + (" (A100 80GB)" if a100 else ""))
    if "speed_select" in got and not any(got["speed_select"].values()):
        add("sm_speed", True, "Speed limits on compute instructions removed")
    return out


def _column(row, word, before):
    """Switches in the fixed rows; row + 1 is the card's second copy."""
    new = word if before is None else word & ~before
    out = []
    for (r, bit), name in ff.COLUMN_ALLOWLIST.items():
        if r == row and new >> bit & 1:
            first = any(s.name == name and s.row == row for s in ff.ALL_COLUMN_FIELDS)
            out.append((COLUMN_OWNER[name], True, COLUMN_TEXT[name] + ("" if first else " (second copy)")))
    return out


def describe(words, before=None, end=None):
    """{row: {"features": [...], "text": str}} for burned rows {row: word}.
    `before` holds the earlier word of a row where it is known. The first
    feature is the one a row is listed under. Rows from `end` on hold startup
    instructions, never fuse records."""
    before, out = before or {}, {}
    for row, word in words.items():
        if row < ff.FF_START:
            parts = _column(row, word, before.get(row))
        else:
            head = words.get(row - 1, 0)
            target = (head >> 6 << 2) if head & 0x3F == 0x3D else None
            own = (word >> 6 << 2) if word & 0x3F == 0x3D else None
            if target in STARTUP:
                feature, text = STARTUP[target]
                parts = [(feature, True, text + ": the value")]
            elif own in STARTUP:
                feature, text = STARTUP[own]
                parts = [(feature, True, text + ": where it goes")]
            elif word & 32 or (end is not None and row >= end):
                parts = []
            else:
                parts = _chain(word)
        if parts:
            parts.sort(key=lambda p: not p[1])          # what it opens comes first
            out[row] = {"features": list(dict.fromkeys(f for f, on, _ in parts if on)),
                        "text": ". ".join(t for _, _, t in parts) + "."}
    return out


def by_feature(info):
    """[(title, "rows 296-304")] of described rows, in the order of TITLES."""
    out = []
    for key, title in TITLES.items():
        rows = [r for r, i in info.items() if key in i["features"]]
        if rows:
            out.append((title, ("rows " if len(rows) > 1 else "row ") + _span(rows)))
    return out


def _number(v):
    try:
        return int(v, 0) if isinstance(v, str) else int(v)
    except (TypeError, ValueError):
        return None


def dump_words(dump):
    """{row: word} of every row a saved scan holds, startup rows included."""
    rows = {**((dump or {}).get("rows") or {}), **((dump or {}).get("tail_rows") or {})}
    return {int(r): _number(v) for r, v in rows.items() if _number(v) is not None}


def table(first, latest, burned):
    """Lines for all 512 rows. first, latest: {row: word}; burned:
    {row: (word, time, old)} from the burn log."""
    now = {**latest, **{r: b[0] for r, b in burned.items()}}
    try:
        end = ff.iff_boundary(tuple(now[r] for r in range(ff.ROW_COUNT)))
    except (KeyError, ff.Refusal):
        end = None                  # a row is missing: describe burned ones only
    known = now if end is not None else {r: b[0] for r, b in burned.items()}
    info = describe({r: w for r, w in known.items() if r >= ff.FF_START or r in burned},
                    {r: b[2] for r, b in burned.items() if b[2] is not None}, end)
    last = {}                       # the card uses the last record of a block
    for r, w in known.items():
        if ff.FF_START <= r < (end or ff.ROW_COUNT) and w != 0xFFFFFFFF and w & 31 not in (0, 31):
            last[w & 0xFFDF] = max(r, last.get(w & 0xFFDF, 0))

    def hx(rows, r):
        return f"0x{rows[r]:08X}" if r in rows else "not read  "
    out = [f"{'row':>3}  {'first scan':10}  {'last scan':10}  {'burned':10}  what it does"]
    for r in range(ff.ROW_COUNT):
        w, text = now.get(r), (info.get(r) or {}).get("text", "")
        if r in burned:
            text = (text or "No description for this row.") + f" Burned {burned[r][1] or 'at an unknown time'}."
        elif w is None:
            text = "-"
        elif w == 0:
            text = "empty"
        elif w == 0xFFFFFFFF:
            text = "cancelled row"
        elif not text:
            text = "fixed fuses" if r < ff.FF_START else \
                "startup instruction" if r >= (end or 488) else "fuse record, no description"
        if end is not None and ff.FF_START <= r < end and w and w & 31 not in (0, 31) \
                and last.get(w & 0xFFDF, r) != r and w != 0xFFFFFFFF:
            text += f" Replaced by row {last[w & 0xFFDF]}."
        out.append(f"{r:>3}  {hx(first, r)}  {hx(latest, r)}  "
                   + (f"0x{burned[r][0]:08X}" if r in burned else "-         ") + f"  {text}")
    return out
