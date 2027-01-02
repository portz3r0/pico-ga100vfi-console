# Features and questions

What each feature of the console does, what it needs, and answers to common
questions. For the steps from a stock card to a finished one, follow the
[user guide](USER-GUIDE.md).

- [What each feature needs](#what-each-feature-needs)
- [Unlock and convert](#unlock-and-convert)
- [VBIOS, InfoROM and ECC](#vbios-inforom-and-ecc)
- [Driver and BAR](#driver-and-bar)
- [Monitor](#monitor)
- [Overclock](#overclock)
- [Test](#test)
- [Help and maintenance](#help-and-maintenance)
- [Common questions](#common-questions)

> **Burning fuses is permanent and can destroy your card.** The unlock is only
> for the **8 GB** CMP 170HX. The console does not check this for you, so
> [check which version you have](USER-GUIDE.md#check-which-version-you-have).

---

## What each feature needs

| Feature | NVIDIA driver | Also needed |
|---|---|---|
| Hunt and burn | Unloaded | A wired Pico and a fan on the card |
| VBIOS and InfoROM tools | Unloaded | For the A100 conversion, your own A100 VBIOS file |
| BAR resize | Unloaded | Nothing else |
| Temperatures, power and load | Loaded | Nothing else |
| Power limit up to 300 W, highest core clock | Loaded | Nothing else |
| **Core offset, power limit above 300 W** | **Loaded, version 615 or newer** | VBIOS `92.00.A0.00.03` and the ROM overrides |
| Memory clock | Loaded | A100 device ID, the BAR startup job and the memory clock unlock. Secure Boot off |
| Benchmark and stress test | Loaded | No other program using the card |
| System log and support bundle | Either | Nothing else |

The console was tested with driver 615.71.09. **Version** in the **Drivers** tab
shows the one you have.

Most features are in **Advanced** mode. Press **Advanced** at the top of the
page to see all tabs.

---

## Unlock and convert

### Guided unlock

**Simple** mode leads you through the unlock in eight steps. It shows what to do
next and keeps later steps locked until you are ready for them. Nothing burns
until you type `BURN`. [Steps](USER-GUIDE.md#3-unlock-the-card)

### What you can unlock

**Minimal** ticks the main unlock. **Full unlock** adds the extra features.
Optional extras are never ticked for you. The console offers only what your card
can do.

| Feature | What it does | Part of |
|---|---|---|
| Compute cores | Turns healthy cores back on | Main unlock |
| Memory | Turns healthy memory groups back on | Main unlock |
| PCIe speed | Removes the factory limit on the link speed | Main unlock |
| Compute override | Keeps full compute speed after a restart | Main unlock |
| ECC memory | Allows the card to find and correct memory errors. It is turned on later, in step 8 | Full unlock |
| Video decode, JPEG decode, optical flow, MIG, NVLink | Turns these parts of the chip on | Full unlock |
| A100 device ID | Makes the computer see an A100. The card then needs an A100 VBIOS | A100 conversion |
| P2P between cards | Lets two or more cards send data straight to each other | Optional extra |
| vGPU | Needed only to share the card between virtual machines | Optional extra |
| OpenGL | Not proven to work. Leave it off | Optional extra |

A burn turns the hardware on. Some features also need support from the driver or
your software before you can use them.

### Hunt

The hunt sends the card short voltage dips through the Pico until its lock
opens. Nothing permanent happens. The normal **adaptive** search chooses its own
settings. [Steps and settings](ADVANCED-GUIDE.md#4-run-the-hunt)

### Burn queue

The list of changes that will be burned. The console checks it first, reads each
change back after writing it, and stops at the first mismatch. Afterwards the
guided unlock lists what was burned by feature, and what each row does. [Steps](ADVANCED-GUIDE.md#5-burn-the-queue)

### Values that are always blocked

Some values have destroyed cards. They are listed at the bottom of **Glitch &
Burn**. The console refuses them when it checks a plan and again right before a
burn. This protects you only in this console, not in other tools.

### Fuse Explorer

Shows which parts of the chip are on, off or defective, and every fuse behind
them. Compare **Stock state**, **Intended** and **NOW (live)**. It only reads. [How to read it](ADVANCED-GUIDE.md#2-read-your-card)

### Saved dumps

Opens earlier scans of this or another card. The first scan of each card is its
factory state and is never overwritten.

---

## VBIOS, InfoROM and ECC

These tools are at the bottom of **Glitch & Burn**. The console saves a backup
before every write. [Steps](ADVANCED-GUIDE.md#6-flash-a-vbios-or-inforom)

### VBIOS flash

Saves the card's VBIOS, or writes a file you choose. You see the progress, each
finished step and the result. Do a cold restart afterwards.

### InfoROM flash

The InfoROM holds the card's identity and ECC settings. You can save it or
restore a backup of the same card. Check yourself that the file belongs to that
card. The card has no second copy, so a bad write is very hard to repair.

### Turn on ECC

**InfoROM patch for ECC** turns on error correction after the A100 conversion.
It does a test run first. ECC finds memory errors and corrects small ones. It is
on after the next restart; a normal restart is enough.

### Reset ECC error counters

Clears the lifetime error counts. It does not repair anything, so real errors
come back. Unload the driver first and restart the computer afterwards. It works
only on cards whose ECC was turned on with this console's method. With several
cards, do one and check it before the next.

---

## Driver and BAR

### Load, unload and blacklist the driver

The **Drivers** tab loads and unloads the NVIDIA driver. **Blacklist** stops it
from loading by itself at startup, which helps while you hunt, burn or flash.
Remove the blacklist when you are done. Both buttons also update the startup
image, which can take a few minutes. Wait for the message before you restart.

### BAR resize (memory window)

With the A100 VBIOS, the card asks for 128 GB of address space. Many computers
do not have that much room, and the card then stays unusable. **Fix the memory
window** chooses a size that fits. A startup job repeats it at every startup, so
leave that job on. [Steps](USER-GUIDE.md#resize-the-bar-memory-window)

---

## Monitor

### GPU Info

One table for all GPUs, with live graphs for the card you click:

- SM and CUDA cores in use
- Temperature of the core, the hotspot and every memory stack. The hottest stack
  has a red border
- ECC errors, power, load, memory used, P-state and clocks

**Download report** saves one file with the card's factory state, all 512 fuse
rows and what every burn does. Keep it.

![GPU Info](images/guide-gpu-info.png)

### HBM Topology

Shows the state and temperature of each memory stack around the chip, and the
PCIe link. It only reads. [More](ADVANCED-GUIDE.md#7-look-at-the-memory-stacks)

### System log

Errors, warnings and GPU faults from this startup and earlier ones. Use it after
a crash. [How to use it](USER-GUIDE.md#look-in-the-system-log)

---

## Overclock

Too high a setting can crash the computer or damage data. Change one thing at a
time and run a [stress test](#stress-test) after each change. [Steps](USER-GUIDE.md#overclock)

![The Overclock tab](images/guide-overclock.png)

### ROM overrides

Small records that the NVIDIA driver applies to its own copy of the VBIOS while
it loads. They open the core offset and allow a wider power limit range. Nothing
is flashed, and **Remove** takes them away again.

> **They work only with NVIDIA driver 615 or newer** and VBIOS `92.00.A0.00.03`.
> Older drivers ignore them. Restart the computer after you install, change or
> remove them.

### Core offset

Raises the core clock by up to 450 MHz. Few cards will be stable at the top of
that range, so start with 50 MHz. Needs the ROM overrides.

### Highest core clock and power limit

Limits on how fast the core may run and how much power it may use. Both work
without the ROM overrides. For a power limit above 300 W, choose 325 or 350 W as
**Highest power limit** under ROM overrides first. More power means more heat in
the card and its power cable.

### Memory clock

Raises the memory clock in small steps and tests all free memory at each one. A
lower clock is set directly, without a test.
After an error, the normal clock comes back. It first needs **Memory clock
unlock**, a kernel module that opens the card's lock at every startup. This does
not use the ROM overrides.

### Presets and startup

Save a set of values as a preset, or press **Apply at every startup** to keep
your settings after a restart. If the computer stops within two minutes of
applying them, the next startup skips them.

---

## Test

### Benchmark

Measures compute, card memory and PCIe speed in about 10 seconds. A full bar is
the most the card can reach at its current clocks. **History** compares the last
10 runs. [Steps](USER-GUIDE.md#run-a-benchmark)

### Stress test

**Memory test** checks the memory. **Full load test** checks the core, power and
cooling. Both check every result, and they stop if the card gets too hot. Choose
1, 5, 30 or 120 minutes. [Steps](USER-GUIDE.md#run-a-stress-test)

---

## Help and maintenance

The first five are buttons at the top of the page.

| Feature | What it does |
|---|---|
| **Support bundle** | Downloads one file for a problem report. It contains serial numbers and names, so [look through it](USER-GUIDE.md#get-help) before you share it |
| **Activity** | Lists everything the console has done and how it ended |
| **Cold reboot** | Turns the computer off for at least 60 seconds and on again. The card needs this after a burn or a VBIOS flash |
| **Version** and **build** | Show what you are running and whether it is up to date. A release can be improved without a new version number, so the build tells two copies apart. Give both when you ask for help |
| **Update** | Appears when a new version is available. Simple mode also shows a notice above the steps. Your scans, backups and settings are kept |
| **Simple** and **Advanced** | Switch between the guided steps and all tools |
| Several cards | GPU Info and Overclock show every card. Hunt, burn and flash work on the one card you choose |

---

## Common questions

### Before you start

#### Which cards does the unlock support?

Only the 8 GB CMP 170HX, which shows as `10de:20c2`. Do not burn the 10 GB
version, `10de:2082`.

#### Can I undo a burn?

No. Fuses are permanent. VBIOS and InfoROM backups can be restored, but they do
not change the fuses back.

#### Do I have to convert the card to an A100?

No. You can unlock the cores and memory and stop there. Untick **A100 device
ID** if you do not have an A100 VBIOS file.

#### Where do I get the A100 VBIOS?

This project does not supply one. The tested version is `92.00.A0.00.03`.

#### Which NVIDIA driver do I need?

Version 615 or newer if you want the core offset or a power limit above 300 W.
The console was tested with 615.71.09.

#### Will I get the same number of cores as someone else?

Not always. Every chip has different defective parts, and those stay off. **SM
after unlock** in Fuse Explorer shows the most your card can reach.

### Unlock

#### How long does the hunt take?

It differs per card. Some open after a few tries, others need many more. If it
keeps failing, see [what to try](ADVANCED-GUIDE.md#4-run-the-hunt).

#### The card is gone after the burn. Is it dead?

Not necessarily. First [set the PCIe link speed to
Gen1](USER-GUIDE.md#set-the-pcie-link-speed-to-gen1) and do a cold restart.
After burning the A100 device ID, `nvidia-smi` does not show the card until you
flash the A100 VBIOS.

#### Is a normal restart enough?

Not after a burn or a VBIOS flash. Those need a cold restart, because the card
keeps its old state until it loses power. For ECC, a normal restart is enough.

#### Why is the live fuse view paused?

The NVIDIA driver is using the card. Reading the fuses at the same time could
hang it. Unload the driver to see them.

#### The ECC patch shows "exit 17, differing objects". Did it fail?

Look at the result above that text. If it says **The ECC setting was written**,
everything is fine. The InfoROM still had the card's old ID, so the first write
was refused. The console corrected the ID, wrote it again and read it back.

### Driver and memory

#### I blacklisted the driver, but it still loads. Why?

Versions before 2.1.2 did not update the startup image. Press
**Update**, then **Blacklist** once more, and wait for the message before you
restart.

#### Why does `nvidia-smi` not find my A100?

The BAR is probably missing. Look at **Memory window (BAR1)** in the **Drivers**
tab and [resize it](USER-GUIDE.md#resize-the-bar-memory-window).

#### Do I lose memory with a smaller BAR?

No. With a 32 GB BAR, all 80 GB stay usable.

#### Why is one memory stack off or defective?

An 80 GB card uses five of its six stacks. That is normal.

#### I see ECC errors. What should I do?

Lower the overclock first, the memory clock above all, and run a memory test.
*Corrected* errors were repaired. *Uncorrected* errors mean that data was
damaged. Resetting the counters does not fix the cause.

### Overclocking

#### Why can I not set a core offset?

Check these in order:

1. The NVIDIA driver is version 615 or newer.
2. The card has VBIOS `92.00.A0.00.03`.
3. The ROM overrides are installed.
4. The computer was restarted after that. **ROM overrides** then says **Active**.

#### It says "The driver is too old"

Install NVIDIA driver 615 or newer and restart the computer. Then install the
ROM overrides, if you have not yet.

#### Do the ROM overrides flash my card?

No. They change only the driver's own copy of the VBIOS.

#### Why are my settings gone after a restart?

That is normal and keeps a bad setting from staying. Press **Apply at every
startup** once your settings have passed the stress tests.

#### Does a higher power limit make the card faster?

Only if your work uses the extra power. On the tested card, stress tests did but
mining did not.

#### Why does `nvidia-smi` still show 1512 MHz?

The driver always reports the normal memory clock. The console installs a
corrected `nvidia-smi` with the memory clock unlock. Open a new terminal to use
it. Other tools may still show 1512 MHz.

### Console

#### Can I open the console from another computer?

Yes, with the IP address of the computer and port `8790`. It has no password, so
use it only on a network you trust.

#### What should I send when I need help?

A [support bundle](USER-GUIDE.md#get-help), made before you restart if you can,
and a short description of what you did and what happened.

More problems and their solutions are in the
[user guide](USER-GUIDE.md#common-problems).
