# User guide

This guide takes a stock 8 GB CMP 170HX to a fully unlocked card and, if you want
it, on to an 80 GB A100. Follow the parts in order.

**Looking for one feature, or an answer to a question?** See
[Features and questions](FEATURES.md). For every tool and setting, see the
[Advanced mode guide](ADVANCED-GUIDE.md).

1. [Wire the Pico to the card](#1-wire-the-pico-to-the-card)
2. [Install the console](#2-install-the-console)
3. [Unlock the card](#3-unlock-the-card)
4. [Finish the A100 conversion](#4-finish-the-a100-conversion)
5. [Resize the BAR and load the driver](#5-resize-the-bar-and-load-the-driver)
6. [Check, benchmark and overclock](#6-check-benchmark-and-overclock)
7. [If something goes wrong](#7-if-something-goes-wrong)

> **Read this first.** Burning fuses is permanent and can destroy your card.
> There is no undo. Do not turn off or unplug the computer during a burn or a
> flash. You do this at your own risk.

> **Only for the 8 GB CMP 170HX.** Do not use this guide or the console's burn
> plan on the 10 GB version. It is a different card, and a burn made for the 8 GB
> version can destroy it. **The console does not check this for you.** Making
> sure you have the right card is your responsibility.

### Check which version you have

Run this on the computer with the card, before you burn anything:

```sh
lspci -nn | grep -i nvidia
```

| The line contains | Your card |
|---|---|
| `10de:20c2` | 8 GB version. You can continue |
| `10de:2082` | 10 GB version. **Stop here** |

### What you need

- An 8 GB CMP 170HX installed in a Linux computer
- A Raspberry Pi Pico 2 or Pico 2 W and a USB cable
- Four short wires, and either a fine-tipped soldering iron or a 3D-printed
  [solderless jig](#option-b-use-a-solderless-jig)
- A fan that blows air over the card
- For the A100 conversion: a signed A100 80GB PCIe VBIOS file. This project
  does not supply one. Version `92.00.A0.00.03` is the one that was tested.

---

## 1. Wire the Pico to the card

> **Flash the Pico before you connect it to the card.** A Pico that still holds
> another program can send the wrong signals to the card. If it is already
> connected, turn the computer off, unplug it and take the wires off the Pico.
> Then flash the Pico and connect the wires again.

**Put the firmware on the Pico**

1. Download the firmware for your board from the
   [latest release](https://github.com/portz3r0/pico-ga100vfi-console/releases/latest):
   `pwmvid-pico2.uf2` for a Pico 2, or `pwmvid-pico2w.uf2` for a Pico 2 W.
2. Hold the **BOOTSEL** button while you plug the Pico into a computer. It
   appears as a USB drive.
3. Copy the file onto that drive. The Pico restarts by itself.

**Connect the wires**

Only go on once the firmware is on the Pico. Turn the computer off, unplug it and take the card out. The Pico connects to
three points on the card and to ground. You can solder the wires or use a jig.

![The connection points on the card](images/wiring-points.png)

| Point on the card | Pin on the Pico |
|---|---|
| `I2CC_SDA` | GP0 (pin 1) |
| `I2CC_SCL` | GP1 (pin 2) |
| Any ground point | GND (pin 3) |
| `PEX_RST_BUF*` | GP22 (pin 29) |

Keep the wires short. Connect them directly, without resistors.

### Option A: Solder the wires

Solder one wire to each point in the picture and one to any ground point. Check
that no solder touches a neighbouring part.

### Option B: Use a solderless jig

This 3D-printed jig presses spring-loaded pins (pogo pins) onto the card, so you
do not solder anything to the card itself. The wires are soldered to the pins.

- Print file: [CMP 170HX pogo pin jig](https://cults3d.com/en/3d-model/tool/cmp170hx-pogopin-solderless-jig)
- Pogo pins: the jig is made for [these](https://www.amazon.com.au/dp/B0FDKM9JLQ)

![The jig on the back of the card](images/jig-fitted.jpg)

With the jig placed as in the picture, the pins are, from left to right:

| Pin | Wire in the picture | Point on the card | Pin on the Pico |
|---|---|---|---|
| 1 | Yellow | `I2CC_SCL` | GP1 (pin 2) |
| 2 | Red | `I2CC_SDA` | GP0 (pin 1) |
| 3 | Green | `PEX_RST_BUF*` | GP22 (pin 29) |
| 4 | Black | Ground | GND (pin 3) |

1. Print the jig, push in the four pins and solder a wire to the top of each.
2. With the computer unplugged, take off the housing on the back of the card and
   keep its screws. Leave the metal bracket around the chip and its screws alone.
3. Place the jig as in the picture and fasten it with two of the housing screws.
   Tighten them gently.
4. Look from the side. Each pin must press on its own point and touch nothing
   else:

![Three pins pressing on their points](images/jig-pins.jpg)

5. Connect the wires to the Pico as shown in the table.

The jig is only for the unlock. Do not move it or the card until the last burn
is finished. Then turn the computer off, unplug it, remove the jig and put the
housing back.

### Before you turn the computer on

> **Keep the card cool.** The CMP 170HX has no fan of its own and can overheat,
> even during the hunt. Point a fan at the card before you turn the computer on
> and leave it running the whole time. Check that the jig does not block the
> airflow.

Put the card back and plug the Pico into a USB port **of the same computer**.

### Set the PCIe link speed to Gen1

Some motherboards do not detect the card at the first restart after the burn.
Setting the link speed to Gen1 helps the computer find the card, so that you can
go on and flash the A100 VBIOS.

1. Turn the computer on and open its BIOS settings, usually with **Del** or
   **F2**.
2. Find the link speed of the slot the card is in. It is often called **PCIe
   Link Speed** or **PCIe Slot Speed**.
3. Set it to **Gen1**, then save and exit.

On HPE ProLiant servers the setting is **Power Management** > **Advanced Power
Options** > **Maximum PCI Express Speed**. Do not use **Intel DMI Link
Frequency** in the same list: it does not change the speed of the slot.

Leave it at Gen1 until the A100 conversion is finished. Part 4 tells you when to
change it back.

---

## 2. Install the console

These commands are for Ubuntu or Debian.

**Download it**

```sh
sudo apt install git python3 python3-serial pciutils
git clone https://github.com/portz3r0/pico-ga100vfi-console.git
cd pico-ga100vfi-console
```

**Make it start with the computer.** The unlock restarts the computer, and the
console has to come back by itself. Run this in the same folder:

```sh
sudo tee /etc/systemd/system/ga100-fuse-console.service > /dev/null <<UNIT
[Unit]
Description=GA100 Fuse Console
After=network.target

[Service]
Environment=PYTHONPATH=$PWD/host
ExecStart=/usr/bin/python3 -m ga100vfi.console --port 8790 --state-dir /root/ga100-fuse-view
Restart=always

[Install]
WantedBy=multi-user.target
UNIT
sudo systemctl daemon-reload
sudo systemctl enable --now ga100-fuse-console
```

**Open it.** Go to `http://localhost:8790` on that computer, or use its IP
address from another one. Choose **Guided**.

![First screen: choose Guided](images/guide-start.png)

> The console has no password. Use it only on a network you trust.

---

## 3. Unlock the card

The guide shows eight steps. The step you are on is marked **you are here**.

### Step 1: Meet your card

Press **Scan my card**. The console reads how many cores your card has now and
how many it can have. Nothing is changed.

### Step 2: Free the card

If the NVIDIA driver is using the card, press **Unload the driver**. The step
turns green when the card is free.

### Step 3: Plan the permanent changes

Choose **Full unlock** for everything most people want, or **Minimal** for the
main unlock only. You can tick or untick any feature.

![The plan for a stock card](images/guide-plan.png)

- **A100 device ID** makes the computer see the card as an A100. The card will
  then not work again until you flash the A100 VBIOS in step 8. **Untick it if
  you do not have that file.**
- **Optional extras** are never ticked for you, and most people do not need
  them.

Press **Check the plan**. The check changes nothing and has to pass before you
can burn.

### Step 4: Find the golden window

Press **Start the hunt**. The console sends the card very short power dips
until its lock opens. Nothing permanent happens in this step. Some cards open
after a few tries, others need many more.

![The window is open](images/guide-window.png)

When it says **Window is OPEN**, go straight to the next step. The window can
close without warning. If it does, run the hunt again.

### Step 5: Burn

> This step is permanent. Do not touch the computer until it has finished.
>
> **8 GB cards only.** If you have not checked your card yet, [do it
> now](#check-which-version-you-have). The console also lets you burn a 10 GB
> card.

Press **Arm & burn queue**, read the message, type `BURN` and confirm.

![Type BURN to confirm](images/guide-burn.png)

Every change is checked right after it is written. If a check fails, the burn
stops.

### Step 6: Cold restart and receipt

Press **Cold reboot & verify**. The computer turns off for about a minute, turns
itself on again and reads the card. If it does not come back, press its power
button.

![The receipt of a finished unlock](images/guide-receipt.png)

The receipt groups the burned rows by what they unlock. Open a group to see what
each row does.

Check that the number of cores matches your plan. Then press **Save full
report** and keep a copy on another computer.

**Not converting to an A100?** You are done here. Continue with
[part 5](#5-resize-the-bar-and-load-the-driver). You can try the link speed on
**Auto**. If the computer then does not find the card, set it back to Gen1.

---

## 4. Finish the A100 conversion

### Step 7: Become an A100

If you ticked **A100 device ID** in step 3, this is already done. If not, you
can burn it here. It needs its own hunt and its own `BURN`.

### Step 8: Finish the A100 setup

Do the five parts in order. Each one opens when the one before it is done.

![Step 8 during a flash](images/guide-setup.png)

1. **Save backups.** Press **Save current VBIOS** and **Save current InfoROM**.
   Copy both files to another computer.
2. **Flash the A100 VBIOS.** Choose your file and press **Flash this VBIOS**.
   Do not turn the computer off while it runs.
3. **Cold restart.** The card uses its new VBIOS only after losing power.
4. **Turn on ECC.** Press **Test run** first. When it passes, press **Turn on
   ECC**.
5. **Restart** to finish. A normal restart is enough for ECC.

While a part is running, a card shows the progress and each finished step. When
it is done, it shows the result and where the backup is. The text of the flash
tool is folded away under **Output of the flash tool**.

**Set the link speed back.** The card is now an A100. Open the computer's BIOS
settings and change the PCIe link speed from Gen1 to **Auto**, **Gen4** or **Maximum
Supported**, whichever it offers. At
Gen1 the card works, but data moves to and from it much more slowly.
After changing it, do a cold restart instead of a normal one, so that the card
starts fresh at the new speed.

---

## 5. Resize the BAR and load the driver

If the NVIDIA driver is not installed yet, install it now. Choose **version 615
or newer** if you want to [overclock](#overclock). Older drivers ignore the ROM
overrides, which the core offset and higher power limits need.

Then switch to **Advanced** at the top of the page and open the **Drivers** tab.
**Version** shows the driver you have.

### Resize the BAR (memory window)

The BAR is the part of the computer's address space used to reach the card's
memory. The console calls it the **memory window**. With the A100 VBIOS, the
card asks for 128 GB at every power-on. Many computers do not have that much
room. The card then gets no window at all, and the driver cannot use it. The
card is not damaged.

**Do you need this?** Look at **Memory window (BAR1)** in the Drivers tab. If
**Address** says *assigned*, skip to [Load the driver](#load-the-driver). If it
says *missing*, resize it:

![A card without a memory window](images/guide-bar.png)

1. Save your work and close other programs. Some computers can freeze during
   the next step. If that happens, restart the computer.
2. If **Driver** shows a name instead of *none*, press **Unload nvidia stack**.
3. Press **Fix the memory window** and confirm. It can take a minute.
4. Check that **Address** now says *assigned* and **Startup job** says *on*.

The console picks the largest size that fits, from 64 GB down to 256 MB, and
fixes every affected card at once. Nothing permanent is written to the card.
The size is lost at every power-off, so the startup job sets it again each time
the computer starts. Leave that job on.

A smaller BAR does not reduce the card's memory. With a 32 GB window, all 80 GB
stay usable.

**If it says no size fits,** open the computer's BIOS settings, turn on
**Above 4G Decoding** if it is there, and try again.

### Load the driver

1. If **Blacklist** says active, press **Remove blacklist** and wait for the
   message. It can take a few minutes.
2. Press **Load nvidia**.

![The Drivers tab with a working card and a 32 GB window](images/guide-drivers.png)

---

## 6. Check, benchmark and overclock

### Watch the card

**GPU Info** shows every GPU in the computer. Click a card to see its details
and live graphs. Temperature colours run from blue (cold) through green,
yellow and orange to red (hot).

**SM / CUDA cores** shows how many of each the card has in use.
**Memory stacks** shows the temperature of each memory stack, A to F. The hottest
has a red border. A stack marked *off* is not in use on that card.
**P-state** is the card's performance state. P0 is full speed. An idle card drops
to a higher number, usually P8, to save power. Green is full speed, yellow is in
between and blue is idle.

![GPU Info](images/guide-gpu-info.png)

The **ECC errors** column should stay at 0. *Corrected* errors were repaired by
the card. *Uncorrected* errors mean that data was damaged.

### Run a benchmark

Close programs that use the card, open **Benchmark** and press **Run
benchmark**. A full bar is the most your card can reach at its current clocks.

![Benchmark results](images/guide-benchmark.png)

Run it before and after a change and compare the two runs under **History**.

### Run a stress test

A stress test shows whether the card is stable. Run one after every overclock
change, or when you suspect a problem. Open the **Stress test** tab.

![A finished stress test](images/guide-stress.png)

| Test | What it does | Use it for |
|---|---|---|
| **Memory test** | Fills all free memory and checks every value | Memory clock |
| **Full load test** | Loads the whole card and checks every result | Core offset, power limit and cooling |

1. Close programs that use the card, and save your work.
2. Choose a test and a time. Start with 5 minutes.
3. Press **Start test**. The card runs hot during the test, so keep your airflow
   on. The test stops by itself if the card gets too hot.
4. Read the result:
   - **Passed:** no errors were found in that time.
   - **Failed:** lower the setting you changed last and test again.

Before you rely on an overclock, run each test for 2 hours. If ECC is on, the
test also fails when the card had to repair memory errors, because that is an
early sign of an unstable memory clock.

These tests do not burn fuses or change your settings.

### Overclock

Overclocking is optional. Too high a setting can crash the computer or damage
data. Change one thing at a time.

![The Overclock tab](images/guide-overclock.png)

**Core offset and power limit**

> **You need NVIDIA driver 615 or newer.** Older drivers ignore the ROM
> overrides. The Drivers tab shows your version.

1. Under **ROM overrides**, press **Install for this card**. With several cards,
   the button shows their number. The overrides support VBIOS `92.00.A0.00.03`.
2. Restart the computer.
3. Set a small core offset, for example 50 MHz, and press **Apply**.
4. Run a [full load test](#run-a-stress-test) before you go higher.

**Raise the power limit above 300 W**

Most users do not need this. Whether it helps depends on your work: on the
tested card the stress tests used the extra power, but mining stayed at about
264 W and did not.

> More power means more heat in the card and its power cable. You need strong
> airflow and a power cable made for the load.

![Choosing the highest power limit](images/guide-power-limit.png)

1. Under **ROM overrides**, set **Highest power limit** to 325 or 350 W.
2. Press **Change to 325 W** or **Change to 350 W**. If the overrides are not
   installed yet, press **Install for this card** instead.
3. Restart the computer. The card still uses its normal 300 W limit.
4. Under **Core and power**, raise **Power limit** by 10 W and press **Apply**.
5. Run a full load test and watch the temperatures before you go higher.

The tested card ran short stress tests with a limit of 325 W. The driver also
accepts 350 W, but that has not been tested under load. To undo the change,
choose 300 W and restart.

**Memory clock**

1. Press **Install** under **Memory clock unlock**. This needs the A100 device
   ID and the startup job from part 5. If packages are missing, the console
   names them.
2. Do a cold restart. The page then says **Open on 1 card**.
3. Close programs that use the card.
4. Choose a target slightly above 1512 MHz and press **Test and apply**.

A lower clock is set directly, without a test. A higher clock
rises in small steps, and each step tests all free memory. After an
error, the normal clock is put back. The card that was tested reached
1809 MHz. Yours may reach more or less.

**Keep your settings**

Settings are lost at a restart. After both [stress tests](#run-a-stress-test)
have passed for 2 hours, press **Apply at every startup**. If the computer stops
within two minutes of applying them, the next startup skips them.

---

## 7. If something goes wrong

### Look in the system log

After a crash or an error, switch to **Advanced** and open the **System log**
tab. It shows the messages of the computer, the kernel and the NVIDIA driver.

![The System log tab](images/guide-syslog.png)

The figures at the top count the errors, warnings and GPU faults of the chosen
startup. A GPU fault is an error the NVIDIA driver reported about the card.
Press a figure to see its messages.

- **Show:** errors only, errors and warnings, or all messages.
- **From:** choose **GPU and driver** to see only messages about the card.
- **Startup:** choose an earlier startup to see what happened before a crash.
- **Search:** type a word to see only messages that contain it.

If GPU faults appear after an overclock change, lower that setting.

The log is only shown, never changed. Known passwords, wallets and tokens are
hidden, but read a downloaded log before you share it.

### Common problems

| What you see | What to do |
|---|---|
| The page does not open | Wait a minute after a restart. Then run `sudo systemctl status ga100-fuse-console` |
| "update check failed", and the tooltip mentions "dubious ownership" or `safe.directory` | Fixed in 2.1.2, but an older version needs help to get there. [Do this once](#update-the-console) |
| No card found | Turn the computer off and reseat the card and its power cables |
| The card is not found after the burn | [Set the PCIe link speed to Gen1](#set-the-pcie-link-speed-to-gen1), then do a cold restart |
| No Pico found | Use a USB cable that carries data, then try another port |
| The card is not accepting fuse reads | Shut the computer down, switch the power supply off for a minute, then start again without loading the driver. A normal restart is not enough |
| The settings the card is using do not match its fuses (before 2.1.2: "FF/live mismatch") | The card was not fully powered off since the last hunt or burn. Shut the computer down, switch the power supply off for a minute, start again and check the plan before you start a hunt. If it comes back right after that, send a [support bundle](#get-help) |
| Most shots are not reaching the card | Check the four wires, ground first. With a jig, turn the computer off and check that every pin touches its point |
| The computer crashes during the hunt, for example with "GHES: Fatal hardware error" | Press **Update** first: before 2.1.1 was updated on 1 January 2027, the console did not turn off the motherboard's PCIe error reports. Then do a cold restart and start the hunt again. If it still crashes, send a [support bundle](#get-help) |
| "An earlier burn of row … was interrupted", but it was another card | Press **Update**. Versions before 2.1.2 could show this for a burn that had succeeded on a different card |
| "Run Check queue first" when you start the burn | A check is valid for five minutes. Press **Check queue** again, then burn |
| The driver loads at startup although it is blacklisted | Press **Update**, then **Blacklist** once more, and wait for the message. Versions before 2.1.2 did not update the startup image |
| "Flash not verified: exit 17, differing objects" in the output of the ECC patch | Harmless if the result says **The ECC setting was written**. The InfoROM still had the card's old ID, so the console corrected the ID and wrote it again |
| The hunt keeps failing | Check that the fan is running, let the card cool, do a cold restart and start the hunt again |
| The window closed before the burn | Run the hunt again. Your plan is kept |
| A burn stopped partway | Do not repeat it by hand. The changes already made are listed, and the rest stay in the plan. Open a new window and continue |
| No picture or driver after burning the A100 ID | Expected until the A100 VBIOS is flashed in step 8 |
| `nvidia-smi` finds no card after the A100 VBIOS flash, or the BAR is missing | [Resize the BAR](#resize-the-bar-memory-window) |
| The core offset cannot be changed | Check that the driver is version 615 or newer, the VBIOS is `92.00.A0.00.03`, and the ROM overrides are installed. Then restart |
| The computer crashed after an overclock | Do a cold restart. This clears the settings |
| `nvidia-smi` shows 1512 MHz after a memory overclock | Open a new terminal. Other tools may still show 1512 MHz |

### Get help

1. Do this before you restart or change anything else, if you can.
2. Press **Support bundle** at the top of the page. It can take half a
   minute and changes nothing.
3. Open a [new issue](https://github.com/portz3r0/pico-ga100vfi-console/issues),
   describe what you did and what happened, give the version and build from the
   top of the page, and attach the file.

The file holds the console and system logs, card scans, a list of all 512 fuse
rows with their meaning, hunt and burn history,
overclock and test results, and details of the driver and the computer. Known
passwords, wallets and tokens are hidden. It still contains serial numbers, the
computer's name and user names. An issue is public, so look through the file
before you attach it.

### Update the console

The top of the page always shows the **version** and the **build** you are running,
and whether an update is available. An improved release can keep its version number.
The build then changes, and the console still offers you the update.

When a new version is available, **Simple** mode shows **Update available** above
the steps, and an **Update** button appears at the top of the page. Press it and
wait for the page to reload. Your scans, backups and settings are kept. The
update does not start during a hunt, burn or flash.

**From 2.1.1 or older: "update check failed".** If the tooltip mentions "dubious
ownership", the old version cannot update itself yet. Run this once in the folder
you installed the console from:

```sh
cd pico-ga100vfi-console
sudo git config --system --add safe.directory "$PWD"
```

Reload the page after a minute and press **Update**. Use `--system`, not the
`--global` from the tooltip: the service does not read that one. Version 2.1.2 and
newer do not need this.

## Words used in this guide

| Word | Meaning |
|---|---|
| Core, compute unit, SM | A block of the card that does calculations |
| Fuse, burn | A tiny switch inside the chip, and changing it permanently |
| Golden window | The moment the card's lock is open and fuses can be written |
| Cold restart | Turning the power off completely for a minute, then on again |
| VBIOS | The card's own startup software |
| ECC | Memory protection that finds and corrects errors |
| BAR, BAR1, memory window | The address space the computer reserves to reach the card's memory |
