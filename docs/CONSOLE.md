# Console reference

Technical details for administrators and developers. To unlock a card, follow
the [user guide](USER-GUIDE.md).

## Starting the console

```sh
sudo env PYTHONPATH=host python3 -m ga100vfi.console [options]
```

It needs root to read the card's registers, load drivers and restart the
computer. `python3-serial` is the only required Python package. The user guide
shows how to run it as a [service](USER-GUIDE.md#2-install-the-console).

| Option | Meaning |
|---|---|
| `--port` | Web port. Default `8790` |
| `--listen` | Address to listen on. Default is every address; use `127.0.0.1` for this computer only |
| `--state-dir` | Where scans, backups and logs are kept. Default `~/ga100-fuse-view` |
| `--bdf` | Card to show first, for example `0000:03:00.0`. Default is the first one found |
| `--poll` | Seconds between readings. Default `1.0` |
| `--rom-dir` | Folder the VBIOS file picker opens |
| `--nvflash-path` | Use another `nvflash` program |
| `--mock` | Demo from a saved scan (`dump.json`), without a card |
| `--rows`, `--ff-buffer`, `--ff-tail-reserve`, `--ff-sm-reserve` | Fuse row range and the rows kept free. Leave these at their defaults |
| `--update-url`, `--update-branch` | Where updates come from |

## Tabs in Advanced mode

The [Advanced mode guide](ADVANCED-GUIDE.md) shows how to use them.

| Tab | Purpose |
|---|---|
| Fuse Explorer | Fuse scan, core and memory map, saved scans |
| Glitch & Burn | Hunt settings, master burn plan, burn queue, VBIOS and InfoROM tools |
| Drivers | Load, unload and blacklist the driver; BAR resize (memory window) |
| GPU Info | All GPUs, live monitor, ECC errors, full report |
| Overclock | ROM overrides, memory clock unlock, core, power and memory clock |
| Benchmark | Speed test and history |
| Stress test | Memory test and full load test, with history |
| HBM Topology | Memory stacks and their state |
| System log | Messages of the kernel, driver and services, from this and earlier startups |

While the NVIDIA driver is using a card, the live fuse view is paused, because
reading those registers can hang the card.

## Safety checks before a burn

The server enforces these. The page cannot skip them.

1. The golden window is open, confirmed by reading the card.
2. The card is the one the plan was made for. Serial and chip ID are compared.
3. The exact queue passed **Check the plan** or **Check queue** within the last
   five minutes. Any change to the queue needs a new check.
4. Every write only turns 0 bits into 1, into a permitted row, in the required
   order.
5. You typed `BURN`. The permission expires after 120 seconds.
6. Each record is read back after it is written. The first mismatch stops the
   burn.
7. Every step is logged before it runs. If the computer stops during a write,
   the next burn is refused until you have reviewed it.

Flashing a VBIOS needs a verified backup and an unloaded driver.

## What is installed on the computer

Nothing outside the state folder is changed until you use one of these options.
Each has its own remove or turn-off button.

| Option | Adds |
|---|---|
| Blacklist | A file in `/etc/modprobe.d`; the startup image is rebuilt if it loads the driver |
| Memory window startup job | `ga100-memory-window.service` and `/usr/local/sbin/ga100-memory-window` |
| ROM overrides | A driver option file and records in `/lib/firmware/nvidia`; the startup image is rebuilt |
| Apply at every startup | A startup service and the saved settings |
| Memory clock unlock | The `gpu_unlock` module (DKMS), its firmware, `/usr/local/sbin/ga100-memory-unlock` and `/usr/local/bin/nvidia-smi` |

**BAR resize.** With the A100 VBIOS a card requests a 128 GB BAR1. If the PCI
bridge has less room, Linux assigns nothing. The console tries 64 GB, 32 GB and
so on down to 256 MB, writes the size to the card's resizable BAR register and
has Linux detect the card again. Upstream bridge windows are reopened as needed.
Several cards are handled together and get the same size. The register resets at
power-off, so the startup job repeats this before the driver attaches.

**Stress tests.** Both use the OpenCL that comes with the NVIDIA driver and run in
a separate process. The memory test writes address-based values, reads them
twice, and reverses every bit on the next pass. One block is written once and
only read afterwards. The full load test gives every work group the same sums, so
all answers must match. New ECC errors fail either test. A test stops when the
core or memory reaches its highest allowed temperature. The last 20 results of
each card are kept.

**ROM overrides.** They need NVIDIA driver 615 or newer, because older drivers
ignore the records, and VBIOS `92.00.A0.00.03`. The console does not install
them with an older driver. Whether they are active is judged by the core offset
range the driver reports.

**Highest power limit.** The board entry of the VBIOS power table holds the
lowest, default and highest limit. The ROM overrides set the lowest to 100 W and
the highest to 300, 325 or 350 W, and correct the checksum. The default stays at
300 W, and the table's other limits are not changed. The table format is
described in the Linux nouveau driver.

**Memory clock unlock.** The source and NVIDIA's files are downloaded and
compared with fixed checksums before anything is installed. The module runs
from the memory window startup job, before the driver, and only on cards with
the A100 80GB PCIe ID. If the computer stops during that startup, the next one
skips this step. Secure Boot must be off.

**nvidia-smi.** The driver always reports the normal memory clock. The added
`/usr/local/bin/nvidia-smi` starts NVIDIA's own program and corrects that one
value from the card's real setting. NVIDIA's files are not changed.

## Files in the state folder

| Path | Contents |
|---|---|
| `dumps/sn-<serial>/` | Fuse scans. `stock.json` is the first scan and is never overwritten |
| `vbios-backups/`, `inforom-backups/` | Backups made before flashing |
| `burn_journal.jsonl` | Every burn and flash step |
| `overclock_*.json` | Presets, applied settings, action log, benchmark and stress test results |
| `console.log`, `user_actions.log`, `campaign.log` | What the console did, what you asked for, and every hunt attempt |

These files contain card serial numbers. Remove them before you publish
anything.

## Support bundle

`GET /api/support_bundle` returns one `tar.gz`. Collecting it only reads. A part
that cannot be collected is listed under `missing` in `manifest.json`, and the
rest still arrives.

| In the file | Contents |
|---|---|
| `manifest.json` | Version, card, list of files, and what is missing |
| `computer.txt` | Linux version, mainboard and BIOS version, PCI devices, address space, link errors |
| `driver.txt` | Modules, driver options, startup jobs, ROM override records, full `nvidia-smi -q` |
| `system-log/` | Warnings, GPU and driver messages, and console messages of this startup and the two before it |
| `fuse-rows.txt` | All 512 fuse rows of the current card: first scan, last scan, burned value and what each row does. Also in the full report |
| `dumps/` | The stock scan of each card in the computer and the five newest scans |
| `burn-log.jsonl`, `campaign.log`, `last-*.json` | Burn, hunt and check history |
| `overclock*.json` | Current settings, presets, actions, benchmark and stress test results |
| `*-backups/` | The logs of the newest flashes |
| `state-folder.txt` | Every file in the state folder, with checksums of the backups |

VBIOS and InfoROM files are not included. `nvidia-smi` is not run while the
driver is unloaded, because it would load it.

## Web API

Every page action uses this API. Requests and answers are JSON. Actions that
change something need `"confirm": true`.

| Method and path | Purpose |
|---|---|
| `GET /api/live` | Current state of the card |
| `GET /api/gpus/all` | Every GPU with its readings |
| `GET /api/full` | Take a full fuse scan |
| `GET /api/inventory` | What can be unlocked on this card |
| `GET /api/glitch/status` | Hunt progress |
| `POST /api/glitch/start`, `/api/glitch/stop` | Start or stop a hunt |
| `POST /api/burn/preview`, `/api/burn/check_queue` | Check without writing |
| `POST /api/burn/queue_start` | Burn a checked queue |
| `GET /api/burn/history` | Verified burns |
| `POST /api/driver/op` | `load`, `unload`, `blacklist` or `unblacklist` |
| `GET`, `POST /api/memory-window` | BAR status, resize and startup job |
| `POST /api/vbios/backup`, `/api/vbios/flash` | VBIOS tools |
| `POST /api/inforom/backup`, `/api/inforom/ecc` | InfoROM tools |
| `GET /api/flash/status` | Flash progress |
| `GET`, `POST /api/oc` | Overclocking, memory clock unlock, benchmark and stress tests |
| `GET /api/syslog` | System log: `level` 3, 4 or 7, `source`, `boot`, `find`, `count` |
| `POST /api/system/reboot` | Cold restart |
| `GET /api/support_bundle`, `/api/full_report/zip` | Downloads |

## Network safety

There is no login. The console refuses requests from other websites and from
unknown host names, but anyone who can reach the port can use it. To limit it to
one computer, start it with `--listen 127.0.0.1` and connect through SSH:

```sh
ssh -L 8790:localhost:8790 user@computer
```
