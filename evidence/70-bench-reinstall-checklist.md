# Card Moving Back to bench-host — Re-Install Checklist

**Date:** 2026-11-16 (AEDT)
**From:** local laptop, eGPU / Thunderbolt 3, `0000:3b:00.0`
**To:** bench-host `operator@bench-host`, direct slot, `0000:41:00.0` (expected)
**Status:** bench-host currently unreachable. **No burns.** Row count unchanged at 3.

---

## 1. bench-host is still down

```
ping bench-host  -> 100% packet loss
```

Nothing can be verified until it answers. Everything below is the checklist to run the moment
it does.

---

## 2. What must move with the card

The Pico is **not** host-side. It taps the GPU's own I2C bus (MP2888B @ `0x25`) and PEX_RST, so
it must travel with the card. That means:

| Item | Laptop now | bench-host after move |
|---|---|---|
| GPU | `3b:00.0` | `41:00.0` (expected) |
| Pico | `/dev/ttyACM0` on laptop | `/dev/ttyACM0` on **bench-host** |
| cmpunlocker modules | built for `6.18.55-2-cachyos-lts` (laptop) | already at `/lib/modules/7.0.0-43-generic/updates/cmpunlocker/` |

The laptop LTS build is not wasted — it proved the build recipe (gcc kernel, `LD=ld`,
`NV_EXCLUDE_KERNEL_MODULES`, gcc-16 warning suppressions). bench-host already has working modules for
its own kernel, so nothing needs rebuilding there.

---

## 3. Post-move verification, in order

```
Step 1  ping bench-host                    -> must answer
Step 2  ssh operator@bench-host "uname -r"     -> expect 7.0.0-43-generic
Step 3  lspci -nn -d 10de:                   -> expect 10de:20c2, note the BDF
Step 4  ff_dump.py --bdf <BDF> --start 300 --end 310
           expect 303 0x00010020 / 304 0x420004C1 / 305 0x00100201, 306-310 blank
Step 5  ls /dev/ttyACM*                      -> pico enumerated
Step 6  v -> clk=150 MHz ; @s -> 23 24 25 26 40 ; z -> cml/pwd/e1/vout
Step 7  SERR# fix on the bench-host root port (single port there, 40:01.1)
```

Step 4 is the identity + state proof. It must match exactly, or stop.

---

## 4. SERR# on bench-host is simpler than the laptop

bench-host has one root port in the path:

```
40:01.1  COMMAND=0407 -> 0007    (bit10 SERR# Enable)
         DevCtl  2937 -> 2933    (bit2 FatalErr+)
```

The laptop needed three bridges fixed because of the Thunderbolt chain
(`00:07.1 / 39:00.0 / 3a:01.0`). On bench-host it is a single `setpci` pair, re-applied every boot.

---

## 5. Timing axis reverts to the validated values

The `d` = 60/90/117 and `gap` = 150/300 grid was calibrated on bench-host's root complex. Moving back
restores that calibration — the eGPU recalibration from evidence 69 is not needed there.

Voltage boundary 353 mV is a VRM property and holds on either host.

So on bench-host the plan returns to the server-validated form:

```
Campaign A  v=353 p=3 pw=198 gap=300, d in {60,90,117} x2 = 6 shots
Campaign B  v=354 p=3 pw=198 gap=300, d in {60,90,117} x2 = 6 shots
Campaign C  single-pulse confinement, 6 shots
```

Still gated behind the Q2 probe (invalidate 289 + 252, chain 1 -> 31) which runs alone first.

---

## 6. State changes

None. Read-only ping. **No burns.** Row count unchanged at 3 (303/304/305).

## 7. Artifacts

- `evidence/70-bench-reinstall-checklist.md` — this document
- `evidence/69-egpu-timing-baseline.md` — eGPU baseline, superseded by the move
