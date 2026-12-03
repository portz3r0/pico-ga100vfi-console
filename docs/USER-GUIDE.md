# GA100 Fuse Console — User Guide

> **WARNING — FUSE BURNS ARE PERMANENT AND CAN BRICK YOUR GPU.** Every burn is
> an irreversible one-time-programmable write: a wrong or malformed record can
> leave the card unbootable or unusable **forever** — there is no undo, no
> reflash, no recovery for many mistakes. **It is entirely YOUR responsibility**
> to verify what you burn — use the read-only Burn Preview, the guard checks,
> readbacks and your own research before arming. **The developer accepts NO
> responsibility** for bricked cards, damaged hardware, lost work or any other
> consequence of using this tool. You are modifying your own hardware at your
> own risk.

Operational guide for the Fuse Console (`python3 -m ga100vfi.console`): what
every control does, the end-to-end unlock workflow, and the complete guard
chain. Reference detail (HTTP API table, systemd unit, every flag) lives in
[CONSOLE.md](CONSOLE.md); this document tells you how to *drive* the tool.
Every behavioral statement here describes the current code and was audited
against it (see `evidence/202-userguide-audit.md`); statements about hardware
behaviour that the code cannot itself prove are marked
**(assumption: …)**.

## 1. What the console is

The console is a self-contained web service — GUI plus HTTP API in one Python
process — for GA100 / CMP 170HX fuse surgery: live read-only register and fuse
viewing, NVVDD voltage-glitch campaigns driven over an RP2350 Pico, guarded
irreversible FF-record burns, driver control, VBIOS / InfoROM flashing,
self-update, and GPU status. It listens on port **8790** by default
(`--port`), has **no authentication** — run it on a trusted network only —
and enforces two structural request guards: a DNS-rebinding check on `Host`
(`(DNS-rebinding guard)`) and a CSRF check on browser `Origin`
(`(CSRF guard)`); foreign hosts get 403.

It refuses — structurally, server-side — every write path it was not designed
to make: probes and dumps are pure reads, the burn preview cannot latch
(`ReadOnlyFuse` raises on every write outside the `CMD_READ` path), and only
the burn itself touches the program hardware. Burns are one-way OTP writes
with a finite row budget, so the whole UI is built around
preview → check → arm → burn → verify.

The console starts and serves **card-less**: with no GA100 in the slot it
shows an honest empty state instead of stale data, and self-detects a card
inserted later on the next poll. Nothing dump-derived is ever presented as
live when it is not — saved data is always labelled with its source (see
*Saved dumps* below).

Mental model: the card boots locked (`DSOV` = 1). A shallow NVVDD dip timed
off the `PEX_RST` release edge makes the fuse block sample itself as unburned
— the **Goldilocks window**: `DSOV` = 0, `CRC_STATUS` == 0x55, privilege masks
open (assumption: the dip mechanism — the fuse block re-sampling itself — is
the working model behind the measured register behaviour, not something the
console code itself proves). Inside that window the console **arms** the fuse
controller (`CMD_SENSE` restores program enable, write locks open) and
**burns FF records** — chain/block/data words appended to blank OTP rows
(assumption: records are replayed at boot with the last record per block
winning — the console's placement and presence logic is built on this boot
replay rule, verified on hardware but not provable from the console code
alone). A **cold boot** then replays the new FF chain: only after that do the
`STATUS_OPT_*` shadows show the unlock (assumption: shadow update requires a
power cycle — the code states it and every workflow here treats it as such).

Dump identity: dumps belong to the **card**, not the slot. Every dump records
the board serial (read from the InfoROM when the driver is unbound, from
`nvidia-smi` when it is bound) and is stored under `dumps/sn-<serial>/`. The
PCIe address is only the transport — after a card swap the console says
`No dump yet for this card` (with the serial) instead of showing the previous
card's dump, and the support bundle labels each dump `current card` or
`different card (serial` with the other serial. Old dump folders on disk keep
working untouched.

## 2. Setup & run

### Requirements

- Linux host with the CMP 170HX installed and the Pico on the **same host**
  (serial device, typically `/dev/ttyACM0`): campaigns need Pico serial +
  PCIe BAR0 access simultaneously.
- The `ga100vfi` package importable (`pip install -e host/`); `pyserial` is
  the only runtime dependency.
- **root**: BAR0 via sysfs `resource0`, blacklist writes under
  `/etc/modprobe.d`, and the cold-reboot path write
  `/sys/class/rtc/rtc0/wakealarm`.
- The `nvidia` driver unloaded (and blacklisted) before glitching; the
  Drivers tab does both.

### Launch

```sh
sudo python3 -m ga100vfi.console --port 8790     # card auto-detected
```

Open `http://<host>:8790` in a browser. Flags:

| Flag | Meaning |
|---|---|
| `--bdf` | pin the live-poll card; **must name a GA100 that is present** — an unknown BDF fails at startup with `fix the BDF or omit --bdf to auto-detect` instead of serving a ghost address |
| `--port` | listen port (default 8790) |
| `--listen` | bind address (default `0.0.0.0`; use `127.0.0.1` + an ssh tunnel for remote access) |
| `--poll` | server probe interval, s (default 1.0) |
| `--state-dir` | state dir for dumps, journal, generated HTML |
| `--rows` | row range to dump (default `0-487`) |
| `--html` | serve this HTML file instead of generating |
| `--ff-buffer` | empty rows kept between the last boot FF and the first burn (default 4) |
| `--ff-tail-reserve` | rows reserved at the end for reverts/corrections (default 12) |
| `--ff-sm-reserve` | rows reserved for re-disabling bad SMs (default 16) |
| `--mock` | serve a recorded `dump.json` instead of a real card (see below) |
| `--rom-dir` | default directory for the VBIOS / InfoROM file picker; when the configured directory does not exist the console falls back to the `nvidia` directory in the home of the user who owns the console code tree |
| `--nvflash-path` | nvflash binary override; default resolution is the vendored `host/bin/nvflash` (or `nvflash_linux`), then `nvflash`/`nvflash_linux` from `PATH`, then the HiveOS locations |

With no card present the console still starts and serves (it prints a
`no GA100 CMP 170HX present` warning and follows a card the moment one
appears). On a validated GA100 the console **auto-enables the BAR** (sets
`PCI COMMAND` memory-enable if the kernel left it clear at cold boot) before
mapping BAR0, so a driver-less card is readable without a manual setpci poke;
the write is config-space only, sits behind the same GA100 identity gate as
every BAR0 access, is idempotent, and is logged once per write.

### Mock mode (no hardware)

`--mock` dump.json serves a recorded dump to the whole UI. Verified against a
live mock server: the read-only panels all work — `/api/live`, `/api/full`,
`/api/dumps`, `/api/stock`, `/api/ff/layout`, `/api/gpus`,
`/api/bound_dump/preflight`, `/api/support_bundle` — and the read-only
**burn preview** (`/api/burn/preview`) runs, judging values against the
mock rows. The write paths refuse with their own exact strings:
`burn not available in mock mode`, `glitch not available in mock mode`,
`driver ops not available in mock mode`, and
`burn check needs a live card — run the console without --mock`.
`/api/inforom/ecc` with `dry_run` succeeds in mock (steps report
`mock: dry-run ok`); real ECC/VBIOS/InfoROM flashes still need their files
and gates.

### systemd

Unit example in [CONSOLE.md](CONSOLE.md#systemd-example) — order after
`network.target`. On SIGTERM the service stops any campaign (which reverts
the VRM) before exiting, so an interrupted run never leaves NVVDD low. A
running systemd service can also update itself in place — see *Self-update*.

## 3. End-to-end workflow

> **WARNING — FUSE BURNS ARE PERMANENT AND CAN BRICK YOUR GPU.** Every burn is
> an irreversible one-time-programmable write: a wrong or malformed record can
> leave the card unbootable or unusable **forever** — there is no undo, no
> reflash, no recovery for many mistakes. **It is entirely YOUR responsibility**
> to verify what you burn — use the read-only Burn Preview, the guard checks,
> readbacks and your own research before arming. **The developer accepts NO
> responsibility** for bricked cards, damaged hardware, lost work or any other
> consequence of using this tool. You are modifying your own hardware at your
> own risk.

1. **First boot (card-less is fine)**: the console serves with
   `No GA100 present — nothing live to show.`; insert the card and the next
   poll self-detects it. The first full dump you save for a card becomes its
   permanent stock baseline (`stock.json`, never overwritten).
2. **Explore** (read-only): press `⟳ Run full dump`, study topology / TPC
   map / FF rows. Compare the three states (`Stock state (this card's factory
   fuses)` / `Intended (this card's defects)` / `NOW (live)`). `CRC_STATUS`
   == 0x55 means the fuse block parses; `DSOV` = 1 means locked (normal).
3. **Plan from INTENDED**: switch the unit view to
   `Intended (this card's defects)` and review the **Proposed burns to reach
   INTENDED** panel — every word decoded, concrete target rows,
   already-present words pre-unticked. Tick exactly what you want to burn and
   press `⤓ Queue these burns` (or build the same queue from the
   `Suggested burns — minimum common unlock` card on Glitch & Burn — the
   selection is shared). Optionally add Advanced unlocks steps (read their
   caveats) or custom records.
4. **Prep drivers** (Drivers tab): `Unload nvidia stack`, then
   `Blacklist nvidia + nouveau`. Campaign start refuses while a driver is
   bound.
5. **Campaign** (Glitch & Burn): pick the target GPU and the pico port;
   review the Burn queue table — each entry shows the row it will burn
   (`row N`, plus `+ mirror` only when the opt-in mirror is on). Strategy
   `fixed v_dip` repeats one v_dip; `adaptive 3D (v_dip · delay · pw)` runs
   the CRC-guided search — recommended for an uncharacterised card. Press
   `▶ Start campaign` (the campaign card starts classify campaigns only —
   burning is a separate action, step 9); every shot logs its outcome
   (`under`/`hit`/`over`/`lost`, `<< GOLDILOCKS` on a pass).
6. **Read the verdict**: the window pill flips to `burn window: OPEN`, the
   campaign ends holding the window (default `hold open — no revert
   (default)`) — no VRM revert — so in-window work is possible.
   Misses/stops/errors always revert; an interrupted run never leaves NVVDD
   low.
7. **Check the row & guards** (Row probe): expect `SAFE TO BURN`, green
   window bits, amber arm-pending rows, placement policy OK. Any edit to
   row/value/mirror invalidates the check — re-check.
8. **Queue the records** — `Suggested burns — minimum common unlock` /
   Advanced unlocks `+ queue`, or the row you just probed (the probe panel
   itself cannot arm or burn; its help line says
   `To burn: queue this row`).
9. **Burn — the ONE trigger**: press `⚡ Arm & burn queue` on the Burn queue
   card (the page's only burn trigger): one request (`POST /api/burn/queue_start`) runs the arm gate (Goldilocks + identity), mints
   the token, and starts the burn campaign — the burn runs *inside the
   campaign process* on the first hit, because the PCIe window dies seconds
   after the campaign loop returns (assumption: window lifetime after the
   loop — measured behaviour recorded in the code's design notes). Each
   record logs row N: `VERIFY OK` (or `ALREADY BURNED`); the campaign ends
   successfully only when **every** record succeeds and, for ≥2 records, the
   whole burned image re-reads correctly twice.
10. **Readback + image verify**: `VERIFY OK` = the bits landed.
    `IMAGE VERIFY FAILED` = they did not — the window is **not** held
    (`— window NOT held`). The queue table's Status column shows the
    per-record result.
11. **Cold boot** the card, then verify on Fuse Explorer: `STATUS_OPT_GPC` /
    `STATUS_OPT_FBP` shadows and the NOW topology are the proof the chain
    took effect. The Proposed burns panel recomputes against the new dump —
    a completed unlock shows `no burns proposed — card already at intended
    state`. A warm `reboot` does **not** power-cycle the card; use the
    header `⏻ Cold reboot 60 s` button (full power-off, then RTC wake —
    see *Header controls*) or power-cycle by hand. Close a held window
    earlier with `⟲ Revert VRM` if you are done in-window.
12. **Verify unlock** under the driver: `Load nvidia`, GPU Info tab —
    SM/VRAM totals should match the fuse ceiling.
13. **Bundle it**: `Support bundle` (header) downloads one tar.gz — console
    logs, dumps, live snapshot, lspci/dmesg, nvidia-smi snapshot,
    interpretation trace, and a manifest pinning the exact build
    (`tool_version`, `tool_git_sha` + `git_sha_source`, `tool_fingerprint`)
    and labelling every dump `current card` / `different card (serial`.
    Attach it when reporting an issue:
    [CONSOLE.md](CONSOLE.md#submitting-a-support-bundle).

## 4. Every panel explained

### Header controls (all tabs)

| Control | Behavior |
|---|---|
| `version: …` pill | self-update indicator: shows the deployed sha (suffix `· up to date` when current, an arrow line naming both shas when an update is available, or `update check failed` when the branch tip is unreachable); checked on load and every 10 min |
| `⬆ Update` button | appears only when an update is available: fetches the configured GitHub branch, hard-resets the deployed checkout onto it, rewrites the `.git_sha` deploy artifact, journals a `console_update` entry, and the service re-execs itself (~3 s); the page polls until the new version answers and reloads. Refusals: `deployed tree is not a git checkout`, `campaign running — the update restart` would kill it, and a dirty dev checkout without the `.git_sha` artifact refuses unless forced. Burns and flashes are separate processes and unaffected |
| `Saved dumps` | opens the history picker `Saved dumps — newest first`: every saved dump of **any** card (serial, dump time, row count, `driver-bound` / `UNVERIFIED` flags, `(current card)` tag); click an entry to browse it; `Close ✕` dismisses; `Dedupe` dry-runs a content-identical dump cleanup (each identical group keeps its oldest dump) and deletes only on confirm |
| `Support bundle` | one tar.gz of logs + dumps + live snapshot + interpretation trace, built fully in memory (never a partial download) |
| `⏻ Cold reboot 60 s` | cold-cycles the **host**: full power-off for 60 s with RTC re-power (`/sys/class/rtc/rtc0/wakealarm`), self-verifying — the console arms the alarm LAST, fsyncs a cold marker BEFORE arming, and on return confirms the cycle actually happened (HiveOS `sreboot` ordering; BMC-independent, works on any hardware). A warm reboot keeps the card powered, so this is the only true card cold cycle from the console (assumption: BIOS allows RTC wake and AC is present — on any failure it falls back to a warm reboot and says so). Opens a `⏻ Cold reboot` confirm dialog |
| `📜 Activity — session history` | modal listing every console action + outcome of the session, persisted server-side (`/api/actions`) |

### Fuse Explorer

![Fuse Explorer tab — row table with FF records](images/console-explorer.png)

*Captured from the current console UI in mock mode on the latest code, including the brick-risk warning banner (representative fuse data);
card serial, host name, IP addresses, username and home paths are masked.*

Live pure-read view of the target card. Controls and indicators:

| Control / indicator | Behavior |
|---|---|
| live pill | `● live —` + timestamp · paused state (server poller pauses while a driver is bound — the snapshot explains itself: `live view paused`, and raw BAR0 reads under GSP can wedge the card; unload on Drivers to resume) · error state prefixed `⚠ ` with the server's reason (e.g. `BAR0 unreadable` — normal mid-glitch) |
| GPU selector | lists **detected** GA100s only (multi-GPU hosts); the effective default carries a `(default)` suffix; an amber banner appears when the console follows a card other than the configured BDF. A saved target that no longer exists (card moved slots, host swapped) is **auto-retargeted** to the detected default — the whole console follows the real card instead of polling a ghost BDF |
| page poll | heavy register-grid redraw rate; default **off** — the interpretation feed, dmesg tail, campaign log and GPU monitor refresh regardless, and all pollers pause when the browser tab is hidden |
| `⟳ Run full dump` | rows 0–487 via fuse `CMD_READ` + hex window, archived to `<state-dir>/dumps/sn-<serial>/<ts>/` (board-serial-keyed; `bdf-<bdf>/<ts>/` when the serial is unreadable); refused while a campaign runs; when no GA100 is present it reports `no GA100 present on this host` — it never dumps the pinned `--bdf` of an absent card |
| empty state | with no dump on screen: `No dump yet for this card` (card present, never dumped) or `No GA100 present — nothing live to show.` (card-less boot) + a `Browse saved dumps` button; the dump-derived panels stay hidden until there is real data |
| card-less banner | `⚠ ` + `no GA100 present on this host` — insert a card and the console self-detects it on the next poll; endpoints answer their honest error meanwhile |
| saved-dump strip | when the shown dump is not the present card's live state, the dump panels are **dimmed** and labelled: `showing saved dump of card serial` + dump time, plus `no GA100 present` or `different card present (serial` with the other serial; while browsing history: `Browsing saved dump — serial` + time with a `← Back to current` button that restores the present card's own newest saved dump; the header meta line gains a `SAVED DUMP OF` prefix |
| interpretation feed | register-change diff (the DSOV change 0x1 → 0x0 the moment a glitch lands) |
| topology + state buttons | GPC/FBP floorsweep vs defective masks; `Stock state (this card's factory fuses)` / `Intended (this card's defects)` / `NOW (live)` — see "The three states" below; dead-but-enabled silicon drawn red-hatched; click any unit for a full register audit dialog |
| TPC map | per-GPC SM availability: green enabled, yellow disabled-healthy (unlock headroom), red defective; "after unlock" is the fuse ceiling |
| row table | all rows with region colouring (MAIN/UNIQ/FPF/FF), mirror pairing, FF decode (`chain/iff/block/data` + block names); filter buttons + search; click a row for its bit breakdown |

**The three states.** The topology and TPC-map views render one of three
disable-mask interpretations of the same defective masks:

- `Stock state (this card's factory fuses)` — **this card's own** first-saved
  dump, kept as `dumps/sn-<serial>/stock.json` (created `O_EXCL` by the first
  full dump only, never overwritten; served by `/api/stock` with its
  provenance line). It replaced a hardcoded SKU template: a card modified
  before the console first saw it shows stock = state at first sight, and any
  stock-vs-now difference is a real fuse change. With no baseline yet the
  view falls back to the now state and says
  `No stock baseline recorded yet — this dump is the first record`.
- `Intended (this card's defects)` — the unlock goal: the disable mask equal
  to this card's own defective mask. Never a payload copied from another
  card.
- `NOW (live)` — what the shown dump/poll actually reads.

**Proposed burns to reach INTENDED.** While the unit/TPC view is in the
INTENDED state, a panel below the TPC map lists the burn records that would
close the gap between the live disable masks and the card's defective masks —
as a **table** (✓ | Burn | Word | Target row | Field | Effect | Status;
multi-word entries share their Burn/Effect cells). Every word carries a
`PROPOSED` badge and a selection **checkbox**; the banner states
`PROPOSED — not burned` (irreversible OTP writes pending a Goldilocks
campaign) and points to the `Tag legend` on the Glitch & Burn tab for badge
meanings. Each word shows its concrete target row from the same allocator the
burn queue uses (`row N`, plus `+ mirror` when the mirror checkbox is on — it
is OFF by default) — the proposed row **is** the row the queue will assign; a
word already in the burn queue shows `in queue — row shown there` instead of a
second allocation (one word, one row). Presence is judged by the replay rule,
not a string match: a word whose block's last live record already equals it
is tagged `ALREADY PRESENT (row` and defaults **unticked**; a word overridden
by a later record of its block is `SUPERSEDED at row N` and stays ticked.
`select all` / `select none` set every checkbox; the pill shows the selected
count. `⤓ Queue these burns` enqueues exactly the selected words through the
same path as the Suggested burns card (shared selection state — both lists
always show the same checkboxes). If a selected word's block has no blank row
after its last record the table says `NO FREE ROW (block` and the queue
refuses to start until space frees up. The panel renders only in the INTENDED
state and recomputes on every dump — after a real burn moves NOW, the next
dump shows fewer or no proposals (`no burns proposed — card already at
intended state`).

![INTENDED state — Proposed burns table: PROPOSED badges, selection checkboxes, Target row column, ALREADY PRESENT badge, Queue these burns](images/console-proposed-burns.png)

*Captured from the current console UI in mock mode on the latest code (representative fuse data with one word seeded as already present);
card serial, host name, IP addresses, username and home paths are masked.*

**Driver-bound guarded capture.** While `nvidia` is bound the live BAR0
poller pauses, but fuse capture stays available: the right rail shows
`Fuse capture available (driver bound)` with the age of this card's last dump
(collapsible via `Collapse ▴` / `Expand ▾`). `Capture fuse dump (driver
bound)` opens a consent panel listing every preflight condition with its read
value and expected value (`/api/bound_dump/preflight`); `Capture now` is
disabled until all pass (`fix the failed conditions first`). The capture is
read-only, double-pass, saved serial-keyed with a `driver_bound` marker, and
its result is honestly badged `UNVERIFIED (driver bound)` — a driver-bound
readback cannot be trusted like an unbound one. Details:
[CONSOLE.md](CONSOLE.md#driver-bound-guarded-capture).

![Capture consent panel](images/console-capture-consent.png)

**Feature inventory.** Below the diagnosis card, `Refresh inventory`
(`/api/inventory`) decodes **every unlockable feature** straight from the
physical fuse array plus the live option/CP/repair readouts — SMs, VRAM
partitions, NVLink, PCIe, DEVID identity, SM/FP64/int8 speed selectors, MIG
system pipes, NVDEC/NVJPG/OFA, ECC + row-remap + poison, OpenGL, VGX — and
renders one row per feature with its state: **at-target** (green — nothing
to burn), **available** (burnable now, with the evidence and caveats
expandable per row), or blocked/not-applicable. It also reports free FF rows
and where the IFF window starts. The panel is strictly read-only, takes a
few seconds (full fuse-array read), and requires the card **unbound from the
driver** — with a driver bound it refuses instead of guessing. Zero-delta
features (e.g. media engines already open at FF level on a CMP SKU) show
at-target with no burn proposed, so the burn queue only ever fills with real
gaps.

### Glitch & Burn

![Glitch & Burn tab — burn payload and campaign panels](images/console-glitch-burn.png)

*Captured from the current console UI in mock mode on the latest code, including the brick-risk warning banner (representative fuse data);
card serial, host name, IP addresses, username and home paths are masked.*

| Card / control | Behavior |
|---|---|
| `Target` | GPU picker + state pill (`● Goldilocks — burn window OPEN` / `● Goldilocks — PLM re-lock, burns allowed` / `● unlocked — window closed (glitch to open)` / `locked (DSOV=` + the live value + `) — glitch first` / `no GA100 detected`, errors prefixed `⚠ `) + serial pill identifying the physical card. The Goldilocks pill is the 4-check privilege state and survives `⟲ Revert VRM` until power cycle — it is **not** the burn window; the pill says so honestly |
| `Burn placement policy` | live row map of the FF region (boot FFs · buffer · **burn zone** · SM re-disable reserve · revert tail), budget pill, and a per-row ✓/✗ hint as you type a row. Placement is **per-block last-wins**: each record lands after its own block's last record; the global burn zone is a display heuristic — on an already-burned card it may collapse (`global burn zone empty — last boot FF row` + the row) while every blank row after each block's own last record stays usable |
| `Row probe (read-only)` | target row; value **typed hex** or `from dump row` (grabs the value from the loaded dump and shows it decoded for verification — IFF values flagged as refused); `burn mirror row too` checkbox — **OFF by default** (the proven reference recipes burned ONE row per FF record; enable only if you specifically want the redundant pair). The panel cannot arm and cannot burn; help line: `To burn: queue this row`. `Check row & guards` runs the dry check: current row value, 0→1 purity, placement-policy verdict, window checks, arm-pending bits |
| window pill | the ONE authoritative burn-window verdict, computed by the server poller and rendered identically in every window widget: `burn window: OPEN` (possibly suffixed `— PLM re-lock, burns allowed`), `burn window: n/a`, or `burn window: closed` with the failing bit names in parentheses |
| `Suggested burns — minimum common unlock` | computes the minimum common unlock from this card's own shadow masks (GPC / TPC unlock words that differ from the per-GPC defective masks / FBP / FBPA-pair), rendered as the same table as the Proposed burns panel, each word decoded, with its concrete `Target row` from the same allocator the queue uses — queue-aware, and a word already queued shows `in queue — row shown there` (one word, one row); per-word selection checkboxes with LAST-WINS-aware `ALREADY PRESENT` / `SUPERSEDED` marking (already-present words default unticked, shared with the Proposed burns panel); `⤓ Queue all needed records` queues the selected words, `+ queue` a single word, or queue a DEVID A/B pair via the **A100 rebrand SKU** dropdown (default `A100 80GB PCIe (0x20B5)`; `+ Queue DEVID A/B pair` fetches `/api/rebrand/plan` for the exact words + first legal FF rows server-side, `custom…` reveals the advanced hex box) |
| `Advanced unlocks — optional, tested permanent unlocks` | optional permanent unlocks proven by executed burns with a `TESTED · EXTERNAL` / `TESTED · INTERNAL` badge — see below |
| `Tag legend` | collapsible card explaining every badge (`PROPOSED`, `VERIFIED`/`UNVERIFIED`, `TESTED · EXTERNAL`/`INTERNAL`, `ALREADY PRESENT`, `PARTIALLY PRESENT`, `SUPERSEDED`, `MANUAL`, `NO FREE ROW`) and the two axes: TESTED = the burn was executed and cards worked; VERIFIED = we know what the word does |
| `Glitch campaign` | fields: `v_dip mV`, `pulses`, `pw µs`, `gap µs`, `delay`, `t_dip µs` (dip timing vs `PEX_RST` release; −60 = the proven regime), `Cooldown s`, `max attempts`, `v_dip strategy` (`fixed v_dip` or `adaptive 3D (v_dip · delay · pw)` — in adaptive the fixed v_dip is ignored), `adaptive v min mV` / `adaptive v max mV`, and the `Lab in-window single-pulse (UNVERIFIED here)` preset for bounded A/B sweeps; `rail trace per shot` checkbox (capture the NVVDD ADC waveform after every shot — needs an ADC/DEBUG pico firmware, adds ~7 s per shot); `pico port` + `⟳ rescan` + `⚡ Flash Pico 2` (sends `b` to the port for a BOOTSEL reboot, writes the `.uf2` stored on this host, reads the firmware banner back); `Goldilocks window` dropdown `hold open — no revert (default)` / `auto-revert VRM`; `▶ Start campaign` / `■ Stop` / `⟲ Revert VRM` (Revert hands PMBus back, closing a held window; refused while a campaign owns the Pico); `autoscroll` for the log |
| `Rail scope` | card under the campaign card (hidden until there is something to show): **live scrolling oscilloscope** — rate picker (100 S/s – 5 kS/s; the bench pico firmware streams 100–2000 S/s) + window picker (1–120 s) + `▶ live scope` / `■ stop`; the service streams the rail from the pico (`S <hz>` firmware command) while idle, and during campaigns the same canvas is fed by the per-shot 240 ns traces with real timestamps (enabling the live scope auto-enables per-shot trace capture; the stream stops automatically when a campaign starts — shared pico serial). Below: the latest shot's NVVDD waveform, a per-shot outcome strip (cyan=goldilocks, red=over, blue=under, grey=lost — works with ANY firmware) and an idle-rail sparkline. On stock firmware without the ADC the waveform cards hide and the note says `no ADC in pico firmware — outcome strip only` |
| stats chips + log | attempts / valid / lost / nack / dsov=0 / goldilocks / burn aborts; on finish: `campaign ended holding the window` + the live window verdict, or `IMAGE VERIFY FAILED` + `— window NOT held` (event + live state); per-shot log lines |
| Burn queue — arm & burn in one action | sits directly under the Glitch campaign card; the page's **only burn trigger**. `⚡ Arm & burn queue` arms and starts the burn campaign in ONE request (`POST /api/burn/queue_start` — no 120 s TTL race; disabled with a one-line reason: `queue empty — add records below` / `campaign already running` / `no GPU selected` / `GPU not Goldilocks — glitch into the window first`). **Preview gate:** `Check queue` must pass first — ONE read-only `POST /api/burn/check_queue` call audits the whole queue (burn order, placement policy, RCHK gate, live row values, last-wins collisions), stamps each row with its verdict, and Arm & burn refuses until the exact queue fingerprint has passed (any queue edit clears the pass; the full audited payload persists to `last-check.json`). The queue **self-sorts to the server burn order** — PLM direct first, FF ascending, IFF last — on load and on every add, so the order can never be wrong. Records all burn in **one** Goldilocks window, rendered as a table (# | Word | Target row | Field | Status | Via | action); while/after a burn campaign the Status column shows the server's per-record result (`VERIFY OK` green / `ALREADY BURNED` amber / `ABORT …` red / `pending` dim); **a record is pruned from the queue only on a `VERIFY OK` / `ALREADY BURNED` readback bound to its EXACT (row, value)** — live during the campaign, and across reloads/restarts via the journal-backed burn history, whose events count only when attributed to the card's own serial (events without a serial never prune; a dump-presence backstop still covers burns done outside this console) — while aborted/failed records stay put so the invalid queue stays visible (fail-stop). FF, PLM **direct** and SS0/SS1 **IFF-macro** records all queue in one campaign (`kind` badges mark the non-FF rows; direct mirror pairs burn together, the RCHK repair-array gate guards direct rows). Rows are assigned per-block last-wins in the safe zone (mirror consumes an even/odd pair) and shown per entry (`row N`, plus `+ mirror`); a typed custom row is reserved before auto-allocation and a row claimed twice blocks the queue (`claimed by two records`); a word whose block has no free row shows `NO FREE ROW (block`; a force-queued already-present word carries the amber tag `already present — likely no-op`; the server re-validates every row |

**Check panel semantics.** The top line is `SAFE TO BURN` / `REFUSED` and
keys off the **window checks only** — `DSOV`=0, `CRC_STATUS` == 0x55, loader
`0x120060`=0, `FUSECTRL_PLM`/`PRIV_MASK` open, `DEBUGCTRL`=0, `SWIFF`=0,
`IFF_CTRL`=0, `FUSECTRL` idle — rendered green ✓ / red ✗. `EFP`,
`PROGRAM_DIS`, `SBFE`, `WDATA_SECURE`, `FUSEWDATA_PLM` appear as **amber
`arm_pending` rows** ("auto-armed at burn via SENSE_CTRL"): they read closed
outside a burn by design and are opened by the arm sequence inside the burn
itself — they never block the check or burn.

![Check result — green window bits, amber arm-pending rows (captured on a previous build)](images/console-check-panel.png)

*Captured on a previous build (horizontal-tab chrome). Check needs a live card — the mock console refuses it with an error line, so this
result panel cannot be re-rendered from mock; the shot is kept as-is rather than replaced with a mock error strip.*

**Burn Preview panel** (`Preview burn (read-only)`): a dry-run of the exact
payload that **cannot write** — the server runs it through a card handle
whose every non-`CMD_READ` write raises. It works any time, even on a cold
card and in mock (`CMD_READ` is gated by `FUSECTRL_PLM`, not `EFP`). It
shows:

- **verdict banner**: `SAFE TO BURN` (green) / `WILL BE INERT` (red) /
  `IMPOSSIBLE` (red — the value would clear bits, which OTP cannot do) /
  `ALREADY BURNED` (amber);
- per row (mirror included): **before → Δ → after** words with the delta
  bits highlighted on a bit strip, and both words **decoded** as FF records
  (`chain/block/data` + block names) when in the FF region;
- **collision scan**: every existing record with the same `(chain, block)`
  key and a **LAST-WINS verdict** — `LAST-WINS: will win` (green), or
  `LOSE to row` + the row (red) → the burn would be **inert** (fix: burn a
  later row); a same-key record at exactly a burned row is called out as
  `record already present at this row` (re-burn is a no-op/ALREADY path);
- **partial-landing hazards**: every delta subset that, if only it latched,
  would *win* its `(chain, block)` key (a partial at the burned row beats
  every earlier record) with data different from the intent — advisory only,
  never a gate. A subset whose data equals the intent's is benign; one a
  strictly-later record overrides is inert. Effects are stated against the
  burned row's effective winner (baseline named in the text), and every burn
  row — mirror included — is analyzed; skipped above 12 delta bits;
- **predicted effect** when decodable: the decoded block's data change and
  the note that `STATUS_OPT_*` shadows update only after power cycle;
- a read-only window / arm-pending / journal status strip.

![Burn Preview — decoded record, LAST-WINS collision verdict, hazards](images/console-preview.png)

*Captured from the current console UI in mock mode on the latest code, including the brick-risk warning banner (representative fuse data);
card serial, host name, IP addresses, username and home paths are masked.*

After a real `VERIFY OK` burn of the same payload, the burn report adds the
**Predicted vs Actual** block: preview after-word and LAST-WINS verdict
against the post-burn readback and post-burn collision rescan — any mismatch
red. Both artifacts persist in the state dir (`last-preview.json`,
`last-burn.json`).

**Advanced unlocks — optional, tested permanent unlocks.** Below the
Suggested burns card, an optional card lists the permanent unlocks **proven
by executed burns** — PCIe Gen4 permanent, PLM unlock (reference-recipe FPF
direct rows), and the compute unlock (full floorsweep + SS0/SS1). Read the
caveats before touching it:

- **Irreversible OTP writes — NOT derived from this card's defect masks.**
  The data words carry the **tested cards'** defect masks; check them against
  this card before burning. Per-step `per-die variant` notes name where the
  tested cards differed.
- Every item carries a **TESTED badge** with its test scope:
  `TESTED · EXTERNAL` (burn executed and confirmed working on cards outside
  this fleet) or `TESTED · INTERNAL` (confirmed on our own cards) — an
  empirical claim: the burn ran and the cards came back working. The
  confidence tag is a **separate axis**: `VERIFIED` = field mapping
  documented in repo evidence / GA100 hwref; `UNVERIFIED` = attribution
  inferred, unresolved. A word can be TESTED but UNVERIFIED: proven to copy,
  not yet understood. No recipe or card-name provenance text appears in the
  UI; the full tag legend lives on the same tab (see `Tag legend` above).
- FF-record steps are queueable and show concrete target rows from the same
  allocator as the queue (`+ queue` enqueues the selected steps;
  `select all FF words` / `select none` set them). PLM column-fuse rows
  (main-array/FPF **direct** deltas, mirrored pairs) and the SS0/SS1
  **IFF-macro** words are queueable too (`kind=direct` / `kind=iff`) — one
  campaign burns FF + direct + IFF records under the same window, matching
  the reference recipe order; direct pairs must queue together and the
  RCHK repair-array gate refuses direct rows colliding with live RIR
  repair entries.
- Last-wins presence applies here too: items badge
  `ALREADY PRESENT — no burn needed` or `PARTIALLY PRESENT` against the
  shown dump.

![Advanced unlocks card — tested permanent unlocks with TESTED · EXTERNAL / TESTED · INTERNAL and VERIFIED/UNVERIFIED badges, PROPOSED target rows, MANUAL direct rows](images/console-advanced-unlocks.png)

*Captured from the current console UI in mock mode on the latest code (Glitch & Burn tab; representative fuse data);
card serial, host name, IP addresses, username and home paths are masked.*

**VBIOS flash panel** (post-DEVID phase). nvflash requires the nvidia kernel
**modules unloaded** (nvidia, nvidia_uvm, nvidia_modeset, nvidia_drm —
unbinding the device alone is not enough); the card shows this as a
`modules: …` pill with an `Unload nvidia modules` shortcut, and the flash
refuses while a campaign runs or any module is loaded. nvflash runs with
`--overridesub` against the **selected GPU** (`target GPU` picker, synced
with the console-wide card selection) — the subsystem-ID mismatch on a
rebranded card is expected and allowed. Controls: `📁 Choose ROM…` (file
picker over the ROM directory, `/api/vbios/browse`, shows size + md5),
`💾 Save current VBIOS` (`nvflash --save` into the state dir, verified
non-empty and not all-00/FF), `run nvflash --protectoff first` (optional —
tick only if nvflash reports protected regions), `⚡ Flash selected ROM`
(always saves and verifies a fresh backup first when the newest backup for
this serial is older than 24 h). Success says
`flash done — cold-boot the card to attach the new VBIOS`. The `nvflash: …`
pill shows the resolved binary (vendored first) and its version; the version
lookup runs only while the nvidia module is absent, because nvflash links
NVML and would auto-load the driver back.

**InfoROM flash panel.** Near-irreversible — no second SPI bank. Same
module-unloaded guard as the VBIOS panel, plus a `card ids: …` pill showing
the card's device/subsystem ids that the gate will compare against.
Controls: `📁 Choose InfoROM (.ifr)…` (picker over `*.ifr`,
`/api/inforom/browse`), `💾 Save current InfoROM` (verified; uses
`nvflash --saveinfo` where the build has it and automatically falls back to
`--save <file>.ifr` on builds that don't — vendored nvflash 5.867 rejects
`--saveinfo` outright), `patch ids on mismatch` checkbox,
`⚡ Flash selected InfoROM`, `🔐 InfoROM patch for ECC`. The flash flow (`/api/inforom/flash`):
confirm → **device-id gate** — the ROM-object device id inside the `.ifr`
must match the card's PCI device id; a mismatch refuses unless `patch ids`
is ticked, which applies the proven 2-byte identity patch to a **copy**
(byte 136 → card device low byte, u16 @140 → card subsystem_device; byte 140
is NOT a checksum) and flashes THAT — then a backup is ALWAYS saved (a
failed backup refuses the flash), the write runs, and the InfoROM is read
back: success requires a **byte-identical** readback, not the nvflash exit
code. Success says `InfoROM flash done + readback identical — cold-boot the
card`; a failed readback reports `READBACK FAILED` and tells you to re-read
before any further write.

**ECC patch button** (`🔐 InfoROM patch for ECC`): runs the vendored
gpu-unlock `patch_inforom.py apply --enable-ecc` flow. It first opens the
**backup-directory browser** (the same file-picker modal, directory mode:
browse real directories, `✔ select this dir` or `use console default` —
no typed paths, so a mistyped dir can't scatter backups; the chosen dir is
echoed in the confirm dialog; an unwritable directory refuses with
`backup dir not writable`), then **always runs `--dry-run` first** (backup +
patch, no write) and refuses to proceed if that fails
(`dry-run failed — NOTHING written`). Only then the real apply, gated on an
explicit confirm — the write touches the `InfoROM EEN object` and is
near-irreversible. Guards: all nvidia modules unloaded and the driver
unbound (the script itself demands it), script + nvflash present
(`patch_inforom.py not found` names the config key to set). Success says
`ECC patch applied — cold boot to activate`; ECC requests take effect at the
next COLD BOOT (PSU off) — verify afterwards with `nvidia-smi -q -d ECC`
(`ecc.mode.current`/pending = Enabled). In mock the dry-run answers
`mock: dry-run ok` without touching anything.

**Never-write reference** card: read-only community claims (The Lab /
allspark) about registers that must never be written — reference text, never
a burn gate.

### Drivers

![Drivers tab](images/console-drivers.png)

*Captured from the current console UI in mock mode on the latest code, including the brick-risk warning banner (representative fuse data);
card serial, host name, IP addresses, username and home paths are masked.*

`Driver state` cards (bound driver, version, blacklist, loaded modules) +
two-step-confirm actions (click → `confirm?` → run): `Load nvidia`,
`Unload nvidia stack` (sysfs unbind + `rmmod` in dependency order),
`Blacklist nvidia + nouveau` (writes
`/etc/modprobe.d/ga100-fuse-blacklist.conf`; manual `modprobe` still works —
intentional, so you stay in control), `Remove blacklist`. Glitching requires
the stack unloaded **and** blacklisted. Driver ops refuse in mock mode
(`driver ops not available in mock mode`).

### GPU Info

![GPU Info tab](images/console-gpu.png)

*Captured from the current console UI in mock mode on the latest code, including the brick-risk warning banner (representative fuse data);
card serial, host name, IP addresses, username and home paths are masked.*

Per-GPU nvidia-smi grid + `Live monitor` card (refresh selector 1s/2s/5s/10s
or off) + `PCIe link (lspci)` state + compute apps + `Allspark readouts`
(community reference values, read-only). Honest banners: `No devices were
found` (nvidia-smi's own output, passed through) is normal while the card is
GFW-dead; when the driver module is absent the console skips nvidia-smi
entirely — `driver not loaded — nvidia-smi skipped` (NVML would auto-load the
driver back, undoing a deliberate unload) — and shows lspci only.

### HBM Topology

![HBM Topology tab](images/console-hbm.png)

The live HBM/GPC die map of the GA100 — it **never writes a register**, so
you can watch it while the card mines. Refreshes every 2 s while the tab is
open (and pauses when the browser tab is hidden).

- **Stack boxes** (A, B, E on the left; C, D, F on the right — the real
  GA100 floorplan): each shows its two FBPs with ✓/✗, the stack state, the
  HBM temperature from the memory controller's own latched sensor poll, and
  which FBPAs are live or dead. States: **active** (all FBPAs up),
  **degraded** (one FBP pair of the stack is dead — the dead FBP is named,
  e.g. `FBP0✗ · FBP2✓`; harvest patterns differ per card), **harvested**
  (SKU-disabled by fuse) and **defective** (dead silicon).
- **GPC grid**: `TPC n/8` per GPC with eight cells each — green = live,
  red = dead TPC.
- **Bottom strip**: PCIe lane fingers + negotiated gen×width + live TX/RX
  throughput, GPU/MEM utilisation bars, power draw vs limit, HBM average
  temperature, the capacity line (`FBPA · GiB · SM · CUDA`) and the raw fuse
  register row.
- **Identity rows** (vendor/density/serial) appear only when the HBM
  `DEVICE_ID` sweep actually returned data — the sweep needs register
  writes that stock drivers drop, so on those drivers the boxes simply
  don't show the row.
- Needs the `gpcprobe.ko` BAR0 reader loaded while the nvidia driver is
  bound (see [CONSOLE.md](CONSOLE.md#hbm-topology)); with the driver
  unbound it reads `resource0` directly. Method & decoder:
  [matstatman/hbmmon](https://github.com/matstatman/hbmmon) (MIT).

## 5. Guard chain

Every row below is enforced in the current code (audit with file:line in
`evidence/202-userguide-audit.md`; `service.py` =
`host/ga100vfi/console/service.py`, `gui.py` = `host/ga100vfi/console/gui.py`).

| Guard | What it prevents | Where enforced |
|---|---|---|
| Typed arm phrase `BURN` | a mis-click burning OTP | server (`arm_api` rejects any other phrase; the confirm dialog is the client gate) |
| Server arm token, 120 s TTL | stale intent burning much later | server (`/api/arm` uuid + expiry; `/api/burn`, `/api/burn/queue_start` and burn-mode `/api/glitch/start` validate token and expiry — `not armed (or arm token expired) — arm first, 120s TTL`) |
| Check bound to the exact payload | probing one payload and acting on another | client (any row/value/mirror edit clears the check and shows `payload edited — re-check`) |
| Check-before-burn | burning with no fresh guard verdict | server (a `/api/burn` without `confirm` is only a dry check; the queue path pre-flights via `Check queue` previews) |
| Burn preview structurally read-only | a "what-if" panel that surprises you with writes | server (`ReadOnlyFuse`/`MockFuseReader` raise on every write outside the `CMD_READ` path) |
| Last-wins collision verdict (`WILL BE INERT`) | burning a record a later existing record already overrides — a wasted row | server (preview collision scan over the FF pool; advisory — the burn itself is not blocked) |
| Last-wins-aware selection defaults | wasting a row re-burning a word that is already effective (last record of its block equals it → `ALREADY PRESENT`, default unticked); silently skipping a word a later record overrides (`SUPERSEDED` stays ticked — re-burn is the fix) | client (shared selection state across Proposed burns / Suggested burns / Advanced unlocks; force-queued present words tagged `already present — likely no-op`) |
| Partial-landing hazard list | a subset of the delta latching and making a *wrong* record authoritative (a partial at the burned row wins over every earlier record) | server (preview enumerates delta subsets per burn row, mirror included, capped at 12 bits; advisory — never a gate) |
| `IMPOSSIBLE` 1→0 refusal | planning a value that clears bits (OTP can only add) | server (preview verdict + `burn_api`/`glitch_start` pure-0→1 rejection) |
| `ALREADY BURNED` detection | re-burning an already-latched row | server (preview; `burn_execute` returns success with zero latching writes) |
| Goldilocks window gate | a burn outside a live window | client (`⚡ Arm & burn queue` disabled unless the GPU is Goldilocks) + server (`burn_execute` ABORTs on the window checks — `ABORT — guard failure (no Goldilocks window)`; `arm_api` refuses to mint a token naming the failing checks) |
| Minimal burn-window bits | programming while DSOV/CRC/loader/PLMs/DEBUG/SWIFF/IFF/idle say the controller is not safe | server (`burn_window`, mirrors `ga100_burn.check_window`; the poller's `burn window:` verdict is the same read-only check) |
| SENSE arm sequence | programming with EFP off or the write locks closed | server (`arm_window`: SENSE ≤1 per attempt, window re-check after SENSE is fatal on failure, `PROGRAM_DIS`=0, `WDATA_SECURE`=0, `SBFE`=0, `FUSEWDATA_PLM` open) |
| EN=1 raise with read-back | pulsing a program command while FUSE_EN is off | server (`burn_execute` writes `EN_SW_OVERRIDE`=1, reads it back, ABORTs on mismatch — no retry) |
| GPIO19 preflight + TRIGGER bracket with restore on every exit | strobing through a wrong mux/inversion/latch; leaving the strobe high after a failure | server + hardware (`burn_execute` preflight ABORTs before any write; masked `GPIO`/`TRIGGER` writes with latch read-back and bit0 poll; `finally` drives GPIO low, re-pulses TRIGGER and restores saved GPIO + EN on every path) |
| Driver-unbound refusal | fuse/BAR0 writes under `nvidia` (corrupts GSP boots) | server (`burn_execute` ABORTs before any write; `glitch_start` refuses; the driver-bound capture path is read-only and preflight-gated) |
| Pure 0→1 payload check | a value that would clear burned bits | server (`burn_api`, `glitch_start` record validation, `burn_check` purity) |
| Row-state (old-value) match | burning against a stale read of the row | server (`burn_execute` aborts unless the row reads exactly the expected old value) |
| `ff_policy` placement | overwriting boot FFs, burning the boot-FF buffer, spending the SM re-disable reserve or the revert tail, IFF (bit-5) values that truncate the FF pool; placement is **per-block last-wins** — a new record must land after its own block's last record | server (hard-enforced in `burn_api` and `glitch_start`; reported by `burn_check`) |
| Mirror-row pairing | a mirror pair diverging | server (burn burns the mirror after the primary; policy checks both rows; pair gets the 2-pass image verify) |
| fsync'd journal + uncertain-state lockout | burning blindly after a crash mid-`CMD_WRITE` | server (`command_may_be_issued` fsync'd **before** EN can latch; unresolved entry ABORTs with `journal_uncertain` until the client re-sends with `ack_uncertain` set; GUI shows an explicit confirm) |
| Campaign success = every record `VERIFY OK`/`ALREADY BURNED` | declaring victory on a partial burn | server (`burn_campaign_final`; an ABORT is logged, not final — attempts keep firing, window not held) |
| 2-pass image verify (≥2 records) | a multi-record burn whose rows individually verify but whose image is wrong | server (`burn_image_verify` re-reads every burned row twice; mismatch → `IMAGE VERIFY FAILED`, window not held, no success claim) |
| Predicted-vs-actual after burn | the plan silently diverging from what latched | server (`after_state` re-scan) + client (Predicted vs Actual table, mismatch red) |
| No-retry policy | repeated latching attempts after an ambiguous failure | server (every window/arm/latch/verify failure ABORTs; SENSE at most once; nothing re-fires) |
| Host / Origin checks | DNS rebinding and cross-site POSTs driving your rig | server (403 on foreign `Host` or mismatched browser `Origin`) |
| Mock refusals | trusting mock as hardware | server (burn, burn check, glitch start, driver ops refuse with their own strings; preview is the deliberate exception) |
| v_dip range 200–500 mV | a typo commanding ~3.5 V onto a ~0.7 V rail | server (`glitch_start` refuses outside range) |
| card_lock / campaign-running refusals | concurrent card access (dump vs burn vs campaign) racing each other | server (busy errors instead of interleaved fuse commands) |
| sysfs GA100 identity gate before any BAR0 mmap/write | fuse `CMD_READ` writes landing on whatever function occupies a pinned BDF after a card swap (an AMD dummy function took writes and rebooted the host, 2026-11-23) | server (`fusedump.require_ga100` via `resolve_target` on every BAR0-touching path: full dump, guarded capture + preflight, burn / check / preview, arm, glitch start, FF layout; `valid_bdf` accepts detected cards only; dump endpoints answer 409 `no GA100 present on this host` when none is; `--bdf` at startup must pass the same gate) |
| BAR auto-enable behind the identity gate | garbage BAR0 reads when the kernel left memory-enable clear at cold boot; config-space pokes on non-GA100 functions | server (`require_ga100`-validated devices only; sets `PCI COMMAND` bit 1 idempotently, one log line per write; failures keep the honest `BAR0 unreadable` path) |
| Driver-bound capture preflight | trusting fuse reads taken under `nvidia`, or capturing while the controller is busy | server + client (`/api/bound_dump/preflight` condition list gates `Capture now`; capture is read-only, double-pass, saved `driver_bound` + verified false and badged `UNVERIFIED (driver bound)`) |
| serial-keyed dump identity | a new card silently inheriting the old card's dump history because it sits in the same slot | server + UI (dumps stored and matched under `sn-<serial>`; last-dump age filtered by serial; bundle manifest labels each dump `current card` / `different card (serial`) |
| stock baseline written once | a later (already-modified) dump silently redefining the card's factory state | server (`dumps/sn-<serial>/stock.json` created `O_EXCL` by the first full dump only, never overwritten; guarded captures never seed it) |
| nvflash module-unloaded gate | nvflash auto-loading / racing the driver: VBIOS and InfoROM flashes refuse while ANY nvidia kernel module is loaded (device-unbound alone is not enough) or a campaign runs | server (`vbios_flash_api`, `inforom_flash_api`, `inforom_ecc_api`) |
| InfoROM device-id gate | flashing an image whose ROM-object device id disagrees with the card (nvflash would refuse with an ID mismatch; a wrong-identity image can misprovision the card) | server (`inforom_flash_api`; `patch ids` applies the 2-byte patch to a copy instead of refusing) |
| InfoROM byte-identical readback | trusting the nvflash exit code after an InfoROM write | server (`inforom_flash_api` re-reads with `--saveinfo`; ok requires md5 equality with the flashed file) |
| ECC dry-run gate | applying an ECC patch that would fail mid-write | server (`inforom_ecc_api` runs `--dry-run` first and refuses to apply when it fails — `dry-run failed — NOTHING written`) |
| Self-update guards | an update destroying dev work or killing a campaign | server (`update_apply_api`: real git checkout required, running campaign refuses, dirty tree without the `.git_sha` deploy artifact refuses unless forced) |

## 6. FAQ / troubleshooting

**Deciding a successful unlock — what to read:**

| Feature | Where | Good reading | Bad reading |
|---|---|---|---|
| Live change feed | Fuse Explorer, activity feed | the DSOV change 0x1 → 0x0 the moment a glitch lands | no change across many shots (window never opened) |
| Three-state topology | Fuse Explorer, state buttons | INTENDED shows every non-defective unit on; STOCK-vs-NOW difference = a real fuse change | `No stock baseline recorded yet — this dump is the first record` (stock view = now view); `ON!` on a dead unit (boots dead silicon) |
| Proposed burns table | Fuse Explorer, INTENDED state | concrete `row N` per word in the `Target row` column (plus `+ mirror` only with the opt-in mirror); already-present words pre-unticked; after a completed unlock: `no burns proposed — card already at intended state` | `NO FREE ROW (block`; `SUPERSEDED at row N` |
| Decoded FF records | Explorer row table + burn payload decode line | chain 1 · block 19 · FBP_DISABLE | `IFF — REFUSED (bit 5 set)` in a proposed value |
| Burn Preview | Glitch & Burn → `Preview burn (read-only)` | `SAFE TO BURN`, LAST-WINS `will win`, zero hazards, predicted effect matches intent | `WILL BE INERT` (lose to a later row), `IMPOSSIBLE`, amber hazard lines |
| Advanced unlocks badges | Glitch & Burn → Advanced unlocks | `TESTED · EXTERNAL`/`INTERNAL` + `VERIFIED` step whose tested values match this card's silicon | `UNVERIFIED` step, `PARTIALLY PRESENT`, `MANUAL` direct rows (outside the queue path) |
| Window pill | Glitch & Burn pill, from the poller | `burn window: OPEN` | `burn window: closed` naming the failing bits; `burn window: n/a` (no live verdict) |
| Classify verdicts | campaign log per shot; target pill | `<< GOLDILOCKS` (all five checks: dsov_zero, fpf_readable, dsov_settable, priv_mask_open, crc_valid) | `under`/`over`/`lost` lines; `hit` = DSOV cleared but another check failed |
| Campaign log + verdict | Glitch & Burn log + stats chips + result | `goldilocks`, `campaign ended holding the window`, every row N: `VERIFY OK` | `exhausted`, `burn aborts` chip, `IMAGE VERIFY FAILED` + `— window NOT held` |
| `goldilocks.jsonl` | `<state-dir>/goldilocks.jsonl` | one JSON line per hit with the winning profile — replayable with the `attempt` / `campaign` CLI at another v_dip | no line = no hit was ever real |
| Readback `VERIFY OK` | burn report / campaign log | `VERIFY OK` (bit-exact readback with EN cleared) | `VERIFY FAIL` — readback does not match |
| Predicted vs Actual | burn report after `VERIFY OK` (needs a prior Preview of the same payload) | both rows ✓ on readback and last-wins | any ✗ MISMATCH row — the image is not what you planned |
| IMAGE VERIFY | campaign chips / mirror-pair burn report | absent (only ≥2-record burns run it, and silence = pass) | red `IMAGE VERIFY FAILED` — STOP, see below |
| GPU Info tab | GPU Info | after driver load: expected SM count / 80 GB, link at full gen/width | `No devices were found` after a burn = card not booting clean |
| Journal history | `<state-dir>/burn_journal.jsonl` | every `command_may_be_issued` followed by its `verified` | a trailing unresolved `command_may_be_issued` = uncertain state |
| Support bundle manifest | header `Support bundle` | `tool_version` / `tool_git_sha` / `tool_fingerprint` pin the exact build; every dump labelled `current card` / `different card (serial` | a `git sha unavailable` warning — match the build by fingerprint against the repo |

**Failure modes & recovery:**

- **Budget exhausted** (result: exhausted): no Goldilocks in
  `max_attempts`. The VRM is reverted automatically; the card is unchanged.
  Re-run (adaptive mode benefits from the accumulated model), or nudge
  v_dip/delay/pw.
- **No free row for a block** (`NO FREE ROW FOR BLOCK` + the block): that
  block's records already reach the end of its usable space — the queue
  refuses to start until space frees up. Placement is per-block: other
  blocks' blank rows stay usable; shrinking the queue (deselecting words)
  may be all it takes.
- **Window closed mid-burn**: the burn ABORTs on the window/arm checks
  (`ABORT — guard failure (no Goldilocks window)`). In a campaign this is
  *not* final — attempts keep firing and the next Goldilocks re-burns; rows
  already latched return `ALREADY BURNED` and count as success, so a mirror
  pair aborted halfway completes.
- **Journal lockout** (`uncertain burn state — resolve journal`): a previous
  burn died between `command_may_be_issued` and `verified` — the write may
  have latched without a readback. Inspect `burn_journal.jsonl` and a fresh
  dump; proceed only with the explicit `ack_uncertain` confirm.
- **Partial burn (mirror pair)**: primary `VERIFY OK`, mirror ABORT/FAIL →
  the pair is half-burned. Re-run the same payload: the burned half reports
  `ALREADY BURNED` (zero latching writes) and the pair finishes; the 2-pass
  image verify then guards the whole.
- **`IMAGE VERIFY FAILED`**: the burned rows do not match the intended image
  on two re-reads — the campaign does **not** hold the window and makes no
  success claim. **STOP — do not retry blindly** (the no-retry policy is
  server-enforced: every verify failure ABORTs and nothing re-fires). Keep
  the journal, take a fresh full dump, and diagnose before spending more
  rows.
- **Update refused**: `deployed tree is not a git checkout` (scp-deployed
  tree without git), `campaign running — the update restart` would kill it,
  or a dirty dev checkout without the `.git_sha` deploy artifact — commit or
  stash first, or force.
- **ECC / InfoROM / VBIOS flash refuses**: read the error — it names the
  cause (modules loaded, driver bound, campaign running, missing
  `patch_inforom.py` or nvflash, device-id mismatch without `patch ids`,
  unwritable backup dir). Nothing is written before all gates pass; the ECC
  dry-run failing means NOTHING was written.
- **Cold boot needed but reboot didn't help**: a warm `reboot` keeps the
  card powered — use `⏻ Cold reboot 60 s` (RTC wake; BIOS must allow RTC
  wake, AC required) or power-cycle by hand.

## 7. Glossary

| Term | Meaning |
|---|---|
| DSOV | `0x820084` fuse-block software-override status: 1 = factory-locked (normal boot), 0 = the glitch worked and shadows are live. |
| EFP | Enable Fuse Program (`0x820078`): program-enable latch; reads 0 outside a burn and is restored by SENSE_CTRL at arm time. |
| FF record | A "fuseless-fuse" chain/block/data word in rows 222–487: `chain` = bits[4:0], `iff` = bit 5, `block` = bits[15:6], `data` = bits[31:16]. Replayed at boot; the last record per (chain, block) wins (assumption: boot replay rule — see §1). |
| Per-block last-wins | Placement and presence are judged per FF **block**: a new record must land after the last row holding a record of its own block, and a word is effective only when its block's last record equals it. This is why already-burned cards keep free rows and why `SUPERSEDED` words need a later re-burn. |
| Goldilocks | The post-glitch state where the fuse block is unlocked but intact: `DSOV` = 0, `CRC_STATUS` == 0x55, PLMs open, FPF readable — deep enough to unlock, shallow enough to keep the CRC. |
| SENSE | `CMD_SENSE` (written to `FUSECTRL`): controller command that re-senses the control fuses and restores program enable inside the window. |
| Mirror row | Optional even/odd row pair (row N and its neighbour) for an FF record — OFF by default: the proven reference recipes burned ONE row per FF record. A half-burned pair is the classic partial-burn failure. |
| Boot FF | The FF records the card shipped with (rows up to `last_occupied`); the policy keeps a buffer after them and never burns on top of them. |
| STOCK / INTENDED / NOW | The three topology/TPC views: the card's own first-saved baseline (`stock.json`), the unlock goal (disable mask = defective mask), and the live registers. |
| Proposed burns | The INTENDED-state panel's record list to reach INTENDED — proposals, not writes; queueing them is the user's decision. |
| TESTED · EXTERNAL / INTERNAL | Advanced-unlock badge: the burn was **executed and the cards came back working** (empirical) — on cards outside this fleet (EXTERNAL) or on our own cards (INTERNAL). The data words carry the *tested* cards' defect masks. |
| VERIFIED / UNVERIFIED | Bit-level attribution axis, independent of TESTED: field mapping documented in repo evidence / GA100 hwref vs attribution inferred, unresolved. A word can be TESTED but UNVERIFIED — proven to copy, not yet understood. |
| PLM | Privilege/Lock Mask (`FUSECTRL_PLM`, `PRIV_MASK`, `FUSEWDATA_PLM`): open (0xFFFFFFFF) = the path is writable; closed = reads/writes are gated. |
| CRC 0x55 | `CRC_STATUS` == 0x55: the fuse block parsed cleanly — the integrity half of the Goldilocks check. |
| NVVDD | The GPU core rail the Pico dips via PMBus (the MP2888B controller at I2C 0x25, per `firmware/pwmvid.c`); the glitch is a timed dip of this rail. |
| PEX_RST | PCIe fundamental reset; its release edge is t = 0 for the glitch timeline. Never driven high by the tooling. |
| Delta | `value & ~current` — the bits actually programmed. The burn writes the delta to `FUSEWDATA`, not the full word. |

---

*Screenshot provenance: all console screenshots in this repo were
captured from the current (v35) console UI running in mock mode (a
recorded, representative fuse dump served to the UI — no burns, no bench
access during capture). The Proposed burns, Advanced unlocks
and Saved dumps shots were captured from the current build's mock
console with placeholder serials (all-zeros / all-ones / all-twos) and
one word seeded already-present to show the `ALREADY PRESENT` badge;
the check-panel shot predates the current
chrome (see its caption). Card serial, host name, IP addresses,
username and home paths are masked throughout.*
