# Advanced mode guide

Advanced mode shows every tool in the console. Use it to choose single changes,
tune the hunt, work with VBIOS and InfoROM files, or look closely at a card.

**First unlock?** Use Simple mode and the [user guide](USER-GUIDE.md). It does
the same job in fewer steps. This guide assumes that the Pico is wired and the
console is running. [Features and questions](FEATURES.md) explains each feature
in short.

1. [Find your way around](#1-find-your-way-around)
2. [Read your card](#2-read-your-card)
3. [Choose what to burn](#3-choose-what-to-burn)
4. [Run the hunt](#4-run-the-hunt)
5. [Burn the queue](#5-burn-the-queue)
6. [Flash a VBIOS or InfoROM](#6-flash-a-vbios-or-inforom)
7. [Look at the memory stacks](#7-look-at-the-memory-stacks)
8. [If something is locked or refused](#8-if-something-is-locked-or-refused)

> **Burning is permanent and can destroy your card.** Advanced mode has the same
> safety checks as Simple mode, but it also lets you enter your own values. The
> console cannot tell whether a value you typed is a good idea.

> **Only for the 8 GB CMP 170HX.** A burn made for the 8 GB version can destroy a
> 10 GB card, and the console does not check this for you. [Check which version
> you have](USER-GUIDE.md#check-which-version-you-have) first.

---

## 1. Find your way around

Press **Advanced** at the top of the page. You can switch back to **Simple** at
any time.

| Tab | Use it to |
|---|---|
| **Fuse Explorer** | See which parts of the chip are on, off or defective |
| **Glitch & Burn** | Plan, hunt, burn and flash |
| **Drivers** | [Resize the BAR and load the driver](USER-GUIDE.md#5-resize-the-bar-and-load-the-driver) |
| **GPU Info** | [Watch temperatures, power and errors](USER-GUIDE.md#watch-the-card) |
| **Overclock** | [Change core, power and memory clock](USER-GUIDE.md#overclock). The ROM overrides need NVIDIA driver 615 or newer |
| **Benchmark** | [Measure the card](USER-GUIDE.md#run-a-benchmark) |
| **Stress test** | [Check that the card is stable](USER-GUIDE.md#run-a-stress-test) |
| **HBM Topology** | See the state of each memory stack |
| **System log** | [Find errors and warnings](USER-GUIDE.md#look-in-the-system-log) |

The buttons at the top work from every tab:

- **Saved dumps** opens earlier scans.
- **Support bundle** downloads everything needed for a [problem
  report](USER-GUIDE.md#get-help). It contains serial numbers and names.
- **Activity** lists everything the console has done and how it ended.
- **Cold reboot** turns the computer off for at least 60 seconds and on again.

**Several cards?** Choose the card before you do anything else, and check its
serial number at the top of the **Glitch & Burn** tab.

---

## 2. Read your card

Open **Fuse Explorer** and press **Run full dump** in the side panel. A dump is
a full scan of the fuses. It changes nothing. Unload the NVIDIA driver first, and
do not scan while another tool is using the card.

![Fuse Explorer with a stock card](images/advanced-explorer.png)

| Button | Shows |
|---|---|
| **Stock state** | The card as it left the factory |
| **Intended** | The card with every healthy part turned on |
| **NOW (live)** | The card as it is now |

- **Green** parts are on.
- **Yellow** parts are off but healthy. These can be unlocked.
- **Red** parts are defective. They can never be used, and the plan leaves them
  off.

The figures at the top belong to the state you chose. The one to compare is **SM
after unlock**. It is the most your card can reach.

**Saved dumps** shows an old scan without touching the card. Burning is locked
while you look at one. Press **Back to current** to return.

---

## 3. Choose what to burn

Open **Glitch & Burn** and go to **Master burn plan**.

![The master burn plan](images/advanced-plan.png)

1. Tick the changes you want. Each line shows the value *now* and *after*.
   **Select all** leaves out the optional extras.
2. Press **Queue the full plan**. This adds the ticked changes to the queue.
3. Go to **Burn queue** and read the list. Press **✕** to remove a line.

> **The queue is what burns, not the ticks.** It may already hold the plan you
> made in Simple mode. Always read the queue before you burn.

**Confidence** tells you what is known about each value:

| Label | Meaning |
|---|---|
| Verified | Burned and read back correctly in your own burn history |
| Field-tested | Recorded as burned on other cards that still work |
| Calculated | Worked out from your card's own readings |
| Untested | From the unlock data, with no burn on record |

**A100 device ID.** After this change the card does not work until it has a
matching VBIOS. Remove it from the queue if you do not have that file. **Use a
different device ID** is for other cards than the A100 80GB. Only `0x20B5` has
been tested.

**Custom records.** You can queue your own value under **Burn queue**: enter a
row and a value, then press **Add custom record**. Test it first with **Preview
burn** under **Row probe**, which only reads. Do this only if you know exactly
what the value does. A wrong record can stop the card from ever starting again.

---

## 4. Run the hunt

The hunt sends short voltage dips until the card's lock opens. Nothing permanent
happens in this step. Unload the driver first, and keep a fan blowing over the
card the whole time.

![Hunt settings](images/advanced-hunt.png)

1. Check that **pico port** shows your Pico. If not, press **rescan**.
   Flash a new Pico before you connect it to the card
   ([user guide, part 1](USER-GUIDE.md#1-wire-the-pico-to-the-card)).
2. Leave the settings as they are for the first hunt.
3. Press **Start the hunt** and confirm. The card restarts at every attempt.
4. When the window opens, go straight to [part 5](#5-burn-the-queue). The window
   can close without warning.

**Glitch hunt & shots** below the settings shows the result of every attempt.

**Changing the settings.** The normal choice is **adaptive**. It learns from each
attempt and picks the voltage, delay and pulse width itself. **Fixed** repeats
exactly the values you enter.

| Setting | Meaning | Default |
|---|---|---|
| v_dip | Voltage during the dip. Lower is stronger | 354 mV |
| pulses | Dips per attempt | 3 |
| pw | Length of each dip | 198 µs |
| gap | Pause between dips | 150 µs |
| delay | How much earlier each dip is sent, because the voltage reacts late | 117 µs |
| t_dip | When the first dip should reach the card, counted from the end of its reset | -60 µs |
| v_restore | Voltage between and after the dips | 750 mV |
| Cooldown | Rest between attempts | 1 s |
| max attempts | When the hunt gives up. 2000 at most | 100 |
| adaptive v min, v max | The lowest and highest voltage the search may use | 300, 380 mV |

If a hunt ends without success, try these in order:

1. Do a cold restart and run the same settings again.
2. Raise **max attempts**.
3. Raise **Cooldown** if the card is warm.
4. Widen the adaptive voltage range a little, for example by 10 mV.

Leave **Goldilocks window** on **hold open**. *Goldilocks* is another name for
the open window. **Revert VRM** closes it and gives voltage control back to the
card. Use it if you decide not to burn.

[Automatic search](ADAPTIVE.md) explains how the search works.

---

## 5. Burn the queue

> This step is permanent. Do not turn off or unplug the computer until it has
> finished. Burn 8 GB cards only.

![The burn queue](images/advanced-queue.png)

1. Press **Check queue**. The check only reads. It is valid for five minutes and
   only for this exact queue, so any change needs a new check.
2. Wait until **burn window** says **OPEN**.
3. Press **Arm & burn queue**, read the message, type `BURN` and confirm.
4. When it has finished, press **Cold reboot** at the top of the page. If the
   card is not found afterwards, [set the PCIe link speed to
   Gen1](USER-GUIDE.md#set-the-pcie-link-speed-to-gen1).
5. Run a new full dump and compare it with your plan.

You can check the queue before the hunt to find problems early. If more than five
minutes have passed when the window opens, check it again.

Every record is read back after it is written. The first mismatch stops the
burn. Finished records leave the queue, and the others stay. Read the log before
you continue.

---

## 6. Flash a VBIOS or InfoROM

The VBIOS is the card's startup software. The InfoROM holds its identity and ECC
settings. Both tools are at the bottom of **Glitch & Burn**.

> Do not turn the computer off during a flash. A bad InfoROM is very hard to
> repair, because the card has no second copy.

**Before you start:** check **target GPU**, unload the driver with **Unload
nvidia modules**, and copy your backups to another computer.

**VBIOS**

1. Press **Save current VBIOS**.
2. Press **Choose ROM** and pick the file. It must match the card's device ID.
3. Press **Flash selected ROM** and confirm.
4. Do a cold restart. The card keeps running its old VBIOS until then.

Leave **run nvflash --protectoff first** unticked, unless the flash fails with a
message about protected regions.

**InfoROM**

| Button | What it does |
|---|---|
| **Save current InfoROM** | Makes a backup |
| **InfoROM patch for ECC** | Turns ECC on. It does a test run first and stops if that fails. Restart the computer afterwards; a normal restart is enough |
| **Reset ECC error counters** | Clears the lifetime error counters. It does not repair memory. The driver must be unloaded. It saves a backup, writes the InfoROM twice and reads it back each time. Restart the computer afterwards |
| **Flash selected InfoROM** | Writes a file you chose, usually a backup of the same card |

Do the cold restart after a VBIOS flash before you turn on ECC.

Each job ends with a result card: whether it worked, the time of each step, the
file and the backup. The text of the flash tool is folded away below it. In the
ECC patch, *exit 17, differing objects* can appear there for the first write.
That is normal after the conversion, as long as the result says **The ECC
setting was written**.

**patch ids on mismatch** is needed only when you restore a backup that was made
before the card became an A100. It changes the ID in a copy. Your backup file
stays the same.

---

## 7. Look at the memory stacks

**HBM Topology** shows the memory stacks around the chip, with the state and
temperature of each one, and the PCIe link and load of the card. It only reads,
so you can open it while the card is working. Temperatures appear while the
NVIDIA driver is loaded.

![Memory stacks of a working 80 GB card](images/advanced-hbm.png)

An 80 GB card has five active stacks. The sixth position is shown as defective.
That is normal and not a fault.

---

## 8. If something is locked or refused

| What you see | What to do |
|---|---|
| **run Check queue first** | Press **Check queue**. Do it again after every change |
| **the last check is more than 5 min old** | Press **Check queue** again |
| **Not glitched into the safe window yet** | [Run the hunt](#4-run-the-hunt) |
| **browsing a saved dump** | Press **Back to current** |
| **nvidia kernel modules loaded** | Unload the driver. Programs that use the card must be closed first |
| **the card is still running its old VBIOS** | Do a cold restart |
| **no pico detected** | Use a USB cable that carries data, then press **rescan** |
| The live view is paused | The NVIDIA driver is using the card. Reading the fuses at the same time could hang it |
| A burn stopped partway | Do not repeat it by hand. See [If something goes wrong](USER-GUIDE.md#7-if-something-goes-wrong) |

Options, files and the web API are in the [console reference](CONSOLE.md).
