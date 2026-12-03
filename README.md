# pico-ga100vfi-console

Fuse Console for NVIDIA GA100 boards (CMP 170HX) — a web GUI over the
[`pico-ga100vfi`](https://github.com/dalzyu/pico-ga100vfi) voltage-glitch
toolchain (itself inspired by
[`kate-land/ga100vfi`](https://github.com/kate-land/ga100vfi)), on generic
RP2350A / RP2350B and RP2040 (KB2040) boards using an I2C-only actuation path.

> **WARNING — FUSE BURNS ARE PERMANENT AND CAN BRICK YOUR GPU.** Every burn is
> an irreversible one-time-programmable write: a wrong or malformed record can
> leave the card unbootable or unusable **forever** — there is no undo, no
> reflash, no recovery for many mistakes. **It is entirely YOUR responsibility**
> to verify what you burn — use the read-only Burn Preview, the guard checks,
> readbacks and your own research before arming. **The developer accepts NO
> responsibility** for bricked cards, damaged hardware, lost work or any other
> consequence of using this tool. You are modifying your own hardware at your
> own risk.

Credits:
- [`kate-land`](https://github.com/kate-land) for discovering the GA100 VFI method,
  the fuse controller map, and the original tooling ([write-up](https://blog.kate.land/posts/using-voltage-glitching-to-unlock-the-a100/)).
- [`mellojello_`](https://github.com/JosiahWhite), who published an 8 GB CMP 170HX write-up concurrently and proved
  out the I2C + `PEX_RST` path first.

MIT licensed. See `LICENSE`.

## Fuse Console (this fork's addition)

The Fuse Console is a self-contained web GUI for the whole GA100 fuse
workflow, built around one goal: **unlock every unlockable (recoverable)
TPC/SM on the card**. Live register/fuse viewing, glitch campaigns,
guarded burns, driver load/unload/blacklist, and GPU status, served from
the `ga100vfi` package:

```sh
sudo python3 -m ga100vfi.console --port 8790
# open http://<host>:8790
# the card is auto-detected — pass --bdf only to choose which one the live
# view watches on a multi-GPU host (burns pick any GA100 at runtime)
```

| Fuse Explorer | Glitch & Burn |
|---|---|
| ![Fuse Explorer tab](docs/images/console-explorer.png) | ![Glitch & Burn tab](docs/images/console-glitch-burn.png) |
| **Drivers** | **GPU Info** |
| ![Drivers tab](docs/images/console-drivers.png) | ![GPU Info tab](docs/images/console-gpu.png) |

*Console screenshots were captured from the current (v35) console UI in
mock mode — a recorded, representative fuse dump served to the UI, no
burns and no bench access during capture; card serials and home paths
are scrubbed at the network layer before render.*

- Four tabs — **Fuse Explorer** (pure-read live poll with a change feed, full
  488-row dumps, GPC/FBP topology, FF-record decode), **Glitch & Burn**,
  **Drivers**, **GPU Info** — in a frozen topbar + vertical tab rail +
  right status rail layout (collapses to stacked rows on narrow windows)
- Unlock-goal interpretation: **DEFECTIVE** comes from the FF-region fuse
  words (permanent dead silicon), the runtime/SKU disable words are *not*
  defects; the TPC map shows `SM now`, the **fuse ceiling** and the
  **unlock headroom** (ceiling − now) — your unlock target per GPC
- Two operating modes: driver **unbound** = full live view + glitch/burn;
  driver **bound** = live view paused (raw BAR0 reads can wedge GSP) with
  a manual guarded capture instead
- Burn values can be typed **or grabbed from a dump row** — the console
  shows the record decoded (`chain/block/data`, known block names) for
  verification, so hex never has to be hand-typed
- Burns are gated behind a typed arm phrase, pure 0→1 payload checks,
  row-state matching, the Goldilocks guard chain, and a hard FF placement
  policy (boot-FF buffer, SM re-disable reserve, revert tail) — all
  enforced server-side
- Campaigns use a fixed `v_dip` or the 3D CRC-guided adaptive planner
  (v_dip/delay/pw),
  and can burn the checked payload in-process on the first Goldilocks
- Campaigns refuse to start while a driver is bound to the card
- **Rail scope + live oscilloscope** on the Glitch & Burn tab (the live
  `S <hz>` stream needs firmware that has it — the RP2040 port firmware
  doesn't, so there the console hides the live-scope control and keeps
  the per-shot trace and idle sparkline, which work on any ADC firmware): per-shot NVVDD
  waveform, per-shot outcome strip and an idle-rail sparkline — the waveform
  cards hide cleanly on stock pico firmware without the debug ADC (the outcome
  strip works with any firmware); a scrolling live rail trace streams from the
  pico (`S <hz>`, 100–2000 S/s) and during campaigns the same canvas is fed
  by the per-shot 240 ns traces with real timestamps — enabling the live scope
  auto-enables per-shot trace capture
- Burn queue self-sorts to the server burn order (PLM first, FF ascending,
  IFF last) on load and on every add; a record leaves the queue only on a
  `VERIFY OK`/`ALREADY BURNED` readback bound to its exact (row, value) and
  the card's own serial (journal events without a serial never prune);
  **Check queue** runs one read-only server-side audit of the whole queue and
  persists the full audited payload to `last-check.json`; **⤓ Queue the full
  plan** reports the queued / already-queued / unselected breakdown
- Driver bound? The paused live view still offers a manual **Capture fuse
  dump (driver bound)**: a read-only preflight (PLM open, loader idle,
  controller idle, canonical read state) gates a consented 512-row
  double-pass `CMD_READ` capture that writes only `CTRL`/`ADDR`/`EN` and
  restores controller state — results are labelled **UNVERIFIED (driver
  bound)** in the UI, the saved dump and the support bundle
  ([docs/CONSOLE.md](docs/CONSOLE.md#driver-bound-guarded-capture))
- One-click **Support bundle** download: console logs + newest dumps + a
  deterministic interpretation trace as one `tar.gz`, ready to attach to a
  bug report. The bundle self-identifies its build (tool version +
  content fingerprint in `manifest.json`, also on `/api/live`), so it
  pins the exact code even when installed outside git
- **User guide** — plain-language operating manual: mental model, every
  control, the complete safeguard table, success-reading features,
  failure recovery, glossary:
  **[docs/USER-GUIDE.md](docs/USER-GUIDE.md)**
- Full reference — requirements, step-by-step workflows
  (explore → prep drivers → glitch → burn → verify), indicator reference,
  HTTP API, systemd unit, troubleshooting:
  **[docs/CONSOLE.md](docs/CONSOLE.md)**

Headless equivalents: `sudo python3 -m ga100vfi.fusedump` (full dump, card
auto-detected) and `ga100vfi-console` (the service) after
`pip install -e host/`.

Everything below is the upstream `pico-ga100vfi` toolchain documentation,
kept intact.

## What it does

A GA100 samples its fuse block once, early in power-on reset. Dropping NVVDD below
the sense-amp threshold across that window makes the block read back as unburned.
The card comes up with `DSOV = 0` (software override unlocked), making the shadow
registers readable and writable.

This repo drives that dip over the board's I2C bus via PMBus commands to the
MP2888B voltage controller, timed off the `PEX_RST` release edge.

Unlocking disabled units on a GA100 goes in four steps:

1. **Glitch to Goldilocks** — run `campaign` to boot the card with software override
   unlocked (`DSOV = 0`), a valid fuse CRC, and open privilege masks.
2. **Arm fuse programming** — re-sense the control fuses so fuse-program enable comes
   back while `DSOV = 0` holds, then turn on software override and clear the write
   and burn locks in the shadow option registers.
3. **Append fuseless-fuse (FF) records** — read the die's defect masks so only good
   units get unmasked (HBM stacks, SMs, PCIe/NVLink, FP capabilities), and burn new
   FF records into blank OTP rows. The controller reads FF records in order and last
   record per block wins, so appending overrides old floorsweeping without touching
   already-burned rows.
4. **Power cycle** — power-cycle so the fuse controller replays the new FF chain on
   a clean boot.

This repo handles the voltage-glitch step (getting the card into the Goldilocks
state). For the deep dive on how the GA100 fuse controller works, read
[Kate's blog post](https://blog.kate.land/posts/using-voltage-glitching-to-unlock-the-a100/).

## How to connect a Pico / Pico 2 to 170HX Board

| Connection | Required? | Purpose |
|---|---|---|
| `GND` | **yes** | common ground between Pico and GPU PCB |
| I2CC SDA + SCL (`GP0` / `GP1`) | **yes** | PMBus to the MP2888B NVVDD controller |
| `PEX_RST` (`GP22`) | **yes** | fundamental reset (`PEX_RST_BUF*`); its release edge is `t = 0` |

That's it — four wires.

A direct **common ground** wire between the Pico and the GPU PCB is highly recommended. You may choose whatever points are convinient for you on the Pico and the GPU PCB.

![Recommended points for connecting to I2CC and PEX_RST_BUF*](docs/images/better_pic(from@ichundes).png)

The `PEX_RST` tap must be a **direct** wire (no series resistor) — U809 drives that
net push-pull, so a series resistor keeps the Pico from pulling it below V_IL.

### Board support

| Family | Boards | Debug ADC pin |
|---|---|---|
| RP2350B *(default, tested)* | Pico 2 W, Waveshare Plus-W | GP42 (ADC2) |
| RP2350A | Pico 2 | GP26–GP29 only |
| RP2040 (KB2040 port) | Adafruit KB2040 | GP26 (A0) |

The console works with the RP2040 port firmware from
[`clee/pico-ga100vfi@port/rp2040-kb2040`](https://github.com/clee/pico-ga100vfi/tree/port/rp2040-kb2040)
**as-is** — no firmware changes are required. Build/flash that firmware
with its own instructions (`-DPICO_BOARD=adafruit_kb2040 -DBOARD_RP2040=ON`);
its pin map is GP0/GP1 I2C, GP10 `PEX_RST`, GP26 ADC, and its BOOTSEL drive
is `RPI-RP2` instead of `RP2350`.

On RP2040 the firmware stays at the SDK default clock (no 400 MHz overclock)
and the ADC runs at ~500 kSa/s (2 µs/sample). The glitch sequence, PMBus
timing and host protocol are identical to the RP2350 builds; the only
console feature the port firmware does not provide is the `S <hz>` live
oscilloscope stream, which the console detects and disables cleanly
(per-shot trace and the idle rail sparkline still work).

### Customizing pin definitions

Edit the `#define PIN_*` macros in [`firmware/board.h`](firmware/board.h), then
rebuild and reflash:

- **`PIN_I2C_SDA` / `PIN_I2C_SCL` (I2CC):** must be **hardware I2C** pins on the
  same controller (`i2c0` or `i2c1`) — hardware I2C is required for deterministic
  1 MHz PMBus timing during the glitch. `board.h` picks `I2C_BUS` automatically from
  `PIN_I2C_SDA` and rejects mismatched pairs at compile time:

  | Controller | Valid SDA pins | Valid SCL pins |
  |---|---|---|
  | `i2c0` *(default: GP0 / GP1)* | `GP % 4 == 0` (`0, 4, 8, 12, 16, 20, 24, 28`, …) | `GP % 4 == 1` (`1, 5, 9, 13, 17, 21, 25, 29`, …) |
  | `i2c1` | `GP % 4 == 2` (`2, 6, 10, 14, 18, 22, 26`, …) | `GP % 4 == 3` (`3, 7, 11, 15, 19, 23, 27`, …) |

- **`PIN_PEX_RST`:** any unused GPIO (`0–29` on RP2350A, `0–47` on RP2350B).
- **`PIN_NVVDD_ADC`:** any ADC-capable pin for your chip (`GP26–GP29` on
  RP2350A, `GP40–GP47` on RP2350B).

*(Note: `firmware/detect.c` is a standalone probe and keeps its own `I2C_SDA = 0`,
`I2C_SCL = 1`, `i2c0` constants.)*

## Build

Prebuilt `.uf2` binaries (RP2350B `pico2_w` and RP2350A `pico2`, normal and debug)
are attached to [GitHub Releases](https://github.com/dalzyu/pico-ga100vfi/releases).
The RP2040/KB2040 port is built from source with its own instructions and
flashed the same way — its BOOTSEL drive is `RPI-RP2` instead of `RP2350`.
To build the console's firmware (RP2350) from source:

```sh
export PICO_SDK_PATH=/path/to-pico-sdk

# Normal build (stock clocks, no ADC — just three wires)
cmake -S firmware -B build -DPICO_BOARD=pico2_w -G Ninja
ninja -C build

# RP2350A (Pico 2)
cmake -S firmware -B build-pico2 -DPICO_BOARD=pico2 -DBOARD_RP2350A=ON -G Ninja
ninja -C build-pico2

```

Outputs `build/pwmvid.uf2` and `build/detect.uf2`. Hold BOOTSEL, plug USB, and copy
the `.uf2` onto the `RP2350` drive (`RPI-RP2` on RP2040). More detail in
[`docs/BUILD.md`](docs/BUILD.md).

### Debug build (budget oscilloscope)

The normal build is minimal: stock 150 MHz clocks, no ADC. For tuning and
debugging, a **debug build** adds a 400 MHz overclock and
NVVDD rail sampling on the family ADC pin — GP42 on RP2350B, GP26 on
RP2350A (wire the NVVDD sense point to `PIN_NVVDD_ADC` from
`firmware/board.h`):

```sh
cmake -S firmware -B build-debug -DPICO_BOARD=pico2_w -DDEBUG=ON -G Ninja
ninja -C build-debug

# RP2350A (Pico 2) debug build
cmake -S firmware -B build-debug-pico2 -DPICO_BOARD=pico2 -DBOARD_RP2350A=ON -DDEBUG=ON -G Ninja
ninja -C build-debug-pico2

```

With `-DDEBUG=ON`:
- 400 MHz overclock (VREG 1.50 V; only QMI M0 CLKDIV is raised, to 8, with a masked write that leaves the bootrom's other timing fields untouched, plus a no-allocate XIP dummy read and __dsb/__isb before the clk_sys switch; the banner prints the M0 timing before and after)
- NVVDD ADC on the family ADC pin (GP42 on RP2350B, GP26 on RP2350A) at ~4.17 MSa/s (240 ns/sample); the RP2040 port's ADC runs at ~500 kSa/s (2 µs/sample)
- `y` dumps a 16384-sample rail trace
- `v` reports the live rail voltage
- `glitch done` includes an `nvvdd=` average

The ADC never feeds the glitch decision — it's purely diagnostic.

## Host usage

Plug the Pico over USB into the **same host machine that has the CMP 170HX
installed** (`/dev/ttyACM0`) — the host client needs both serial control of the
Pico and direct PCIe BAR0 access to the card. Make sure `nvidia` is
unloaded and blacklisted (otherwise the driver re-locks the VRM and binds before you
can inspect BAR0).

```sh
# Install once (or prefix commands with PYTHONPATH=host)
pip install -e host/

# Recommended: pick (v_dip, delay, pw) automatically per shot (see docs/ADAPTIVE.md).
sudo python3 -m ga100vfi campaign --bdf 0000:1a:00.0 --adaptive

# If you already know your card's working profile (e.g. from a previous adaptive run):
sudo python3 -m ga100vfi campaign --bdf 0000:1a:00.0 --v-dip 358 --delay 117 --pw 198

# Single-shot & diagnostic commands
sudo python3 -m ga100vfi baseline --bdf 0000:1a:00.0   # shadow fuse snapshot
sudo python3 -m ga100vfi classify --bdf 0000:1a:00.0   # restore BAR0 + run the 5 checks
sudo python3 -m ga100vfi attempt --pulses 3 --v-dip 354 --t-dip -60 --v-restore 750 --pw 198 --gap 150 --delay 117 --trace
sudo python3 -m ga100vfi revert                         # hand VRM back to PWM-VID
```

`campaign` fires at most `--budget` attempts (default 500). It exits `0` in the
Goldilocks state with a JSON verdict on stdout and the VRM already handed back to
stock PWM-VID control, or `1` when the budget runs out. `--adaptive` picks
`(v_dip, delay, pw)` per shot from the CRC-classified outcomes so far; how, and its
results, are in [`docs/ADAPTIVE.md`](docs/ADAPTIVE.md).

Each Goldilocks run, adaptive or not, appends one JSON line to `--log` (default
`goldilocks.jsonl` in the working directory): local time with UTC offset, the board
serial from the card's InfoROM (`null` if the card has none), the BDF, the attempt
count, and the winning glitch profile (every `g` parameter, as in
`host/ga100vfi/glitch.py` `Attempt`). Replay a profile with `attempt`, or reuse its
`v_dip_mv` / `delay` / `pw` with `campaign`. The file holds your card's serial; keep
it out of anything you publish.

## The glitch

`t = 0` is the `PEX_RST` release edge.

| Time | Action |
|---|---|
| t = −1300 / −1200 µs | lower `VOUT_MIN` (`0x20`) and enable PMBus control (`E1 = 0xC2FA`) |
| t = −1000 µs | assert `PEX_RST`; set rail to 600 mV |
| t = `td − delay` | triple-pulse `VOUT_COMMAND` dips (`pw` µs low, `gap` µs high) |
| t = 0 µs | release `PEX_RST` (GPU samples fuses around this edge) |
| t = `post` + 10 / +60 µs | restore `VOUT_COMMAND` = `0x7E` (stock) and `VOUT_MIN` = `0x30` |
| t = `post` + 500 ms | hand back to PWM-VID mode (`E1 = 0xC2EA`), unless `revert=0` |

A single deep dip zeroes the whole fuse block (`CRC = 0x00`). Reaching Goldilocks
(`DSOV = 0`, `CRC = 0x55`, PLMs = `0xffffffff`) takes a **shallow three-pulse**
waveform that knocks out only the row 0/1 control fuses:

```
u                                        # unlock + config-id 0x1229 (stops devinit re-locking)
g 354 -60 750 -20 0 1 0 3 198 150 117 0   # shallow triple pulse (revert=0 for fast campaign)
```

**Note:** This glitch has only been tested on two CMP 170HX cards so far. Silicon, VRM, and
board-to-board variation means other cards may need fine-tuning (`--v-dip`,
`--t-dip`, `--delay`, `--pw`, `--gap`; use `attempt --trace` to inspect the rail).
Full command set: [`docs/PROTOCOL.md`](docs/PROTOCOL.md).

### Measured waveform & 100-shot telemetry

Across a 100-attempt run with the settings above (`240 ns/sample` DMA trace captured
on every shot, `56.9 s` total):

- **14 Goldilocks hits** (`14.0%` per shot) · **86 clean misses** (`DSOV = 1`) ·
  **100/100 PCIe link-up** (`0` untrained-link drops, `0` I2C NACKs).
- **Throughput:** `~181 ms` per shot in `campaign` (`~5.5 shots/s`, `40.5 ms` glitch
  + `140.3 ms` PCIe link/BAR0 restore; trace dumps add `~376 ms` when enabled).
  Median time to Goldilocks is ~5 shots (`< 1 s`); 95% probability by ~20 shots
  (`~3.6 s`).
- **Command → rail lag:** measured `~46 µs` on the Pulse 1 falling edge, with
  Pulse 1 cleanly straddling `t = 0` (`~0.320 V` dip vs `~0.725 V` restore).

![Captured NVVDD triple-pulse waveform at 240 ns/sample and zoomed Pulse-1 edge showing ~46 us command-to-rail lag](docs/images/nvvdd-waveform.png)

![100-shot outcome breakdown, cumulative Goldilocks probability, and per-attempt latency breakdown](docs/images/campaign-telemetry.png)

## Repository layout

Regenerated from git ls-files (top two levels; deeper entries annotated):

```
.github/
  FUNDING.yml      funding platforms (buy_me_a_coffee)
LICENSE            MIT license
README.md          this file
docs/
  ADAPTIVE.md      `campaign --adaptive`: 3D CRC-guided search, flags, hardware and sim results
  BUILD.md         prerequisites, per-family build, flashing, verification
  CONSOLE.md       the Fuse Console: UI, end-to-end unlock workflow, API, burn safety model, systemd unit
  PROTOCOL.md      serial command set and firmware safety invariants
  USER-GUIDE.md    plain-language operating manual (safeguards, success reading, recovery, glossary)
  images/          wiring diagrams, tap-point photos and console screenshots (17 files)
firmware/
  board.h          pin map (single source of truth)
  pwmvid.c         main firmware: timed voltage stage + reset pulse
  detect.c         standalone I2C probe (plain Pico 2)
  CMakeLists.txt   builds pwmvid + detect; defaults to BOARD_RP2350B
host/
  pyproject.toml   packaging (`pip install -e host/`; scripts `ga100vfi`, `ga100vfi-console`)
  uv.lock          locked host dependencies
  bin/             vendored `nvflash` binary (VBIOS/InfoROM flash paths)
  ga100vfi/        the Python package (below)
```

`host/ga100vfi/`:

```
  __main__.py      `python3 -m ga100vfi` entry
  cli.py           `ga100vfi` CLI (`campaign`, `attempt`, `classify`, `baseline`, `revert`, `share`)
  bar0.py          BAR0 mapping, post-reset sysfs restore, and register access
  classify.py      the five Goldilocks per-attempt checks
  glitch.py        serial client and attempt issuance
  adaptive.py      `campaign --adaptive` 3D (v_dip, delay, pw) CRC-guided planner
  sim.py           simulated cards for tuning the planner (`python -m ga100vfi.sim`)
  telemetry.py     per-run JSONL telemetry writer and opt-in anonymized upload
  fusedump.py      full read-only fuse dump (rows 0–487 via CMD_READ) + TPC/SM interpretation
  guarded.py       driver-bound guarded fuse capture (preflight + write allowlist)
  advanced_unlocks.py  tested permanent-unlock recipes (single source for the UI card)
  version.py       self-describing provenance (VERSION, git sha, fingerprint)
  console/         web console: `python3 -m ga100vfi.console`
    __main__.py    module entry
    service.py     HTTP service + glitch/burn/driver/gpu/adc endpoints
    gui.py         the tabbed dark GUI (static + live HTML generator)
    ga100_ff.py    FF-record decode tables
```

## Safety

- **Avoid excessive glitching.** Test boards have survived thousands of attempts, but
  repeatedly browning out NVVDD stresses the VRM and power delivery — run campaigns
  at your own risk.
- **Never drive `PEX_RST` high.** The firmware drives it low only and releases to
  high-Z; driving 3.3 V into that 1.8 V push-pull net can damage the buffer/GPU.
- **Keep NVVDD protected.** After every dip the firmware restores `VOUT_COMMAND` to
  stock and hands control back to PWM-VID (`revert=1` by default, or on `campaign`
  exit / `revert`).
- **Never power-cycle the host mid-boot.**

## Addendum: Defective vs. Disabled

Many will wonder why there are extra SMs and FBPs available to unlock — if the
card could be sold as a higher SKU for more money, why cut it down? Part of it is
price discrimination: the 170HX is artificially trimmed to target a specific market.

Still, it isn't always just segmentation. Many of the non-defective but disabled
units have worse performance characteristics, or even quirks that make them
unusable, while others work fine. The former most likely failed NVIDIA's targets for
parametric yield, while the latter were just disabled for segmentation (after all,
NVIDIA can't sell 128 SKUs of GA100 varying from 1–128 SMs!). On the flipside,
there's a slim possibility that some "defective" units end up working in your
tests — those likely missed NVIDIA's bar for functional yield, even if they happen
to pass your specific workloads.

This is all conjecture and best guesses, though. Take it with oceans of salt and
do not consider this advice.

## Disclaimer

> **WARNING — FUSE BURNS ARE PERMANENT AND CAN BRICK YOUR GPU.** Every burn is
> an irreversible one-time-programmable write: a wrong or malformed record can
> leave the card unbootable or unusable **forever** — there is no undo, no
> reflash, no recovery for many mistakes. **It is entirely YOUR responsibility**
> to verify what you burn — use the read-only Burn Preview, the guard checks,
> readbacks and your own research before arming. **The developer accepts NO
> responsibility** for bricked cards, damaged hardware, lost work or any other
> consequence of using this tool. You are modifying your own hardware at your
> own risk.

Use at your own risk. I am not responsible for bricked cards, toasted VRMs, dead
boards, thermonuclear war, or anything else that happens from using this tool. You
are choosing to modify your own hardware.

## Support

This repository is a fork — the glitch toolchain and firmware are the original
work of [dalzyu](https://github.com/dalzyu).

The Fuse Console, its GUI and the unlock work in this fork are maintained by
[Razk](https://github.com/portz3r0) — if the console made your surgery easier,
you can buy me a coffee:

<a href="https://buymeacoffee.com/razk"><img src="https://www.buymeacoffee.com/assets/img/custom_images/yellow_img.png" alt="Support the Project" width="180"></a>
