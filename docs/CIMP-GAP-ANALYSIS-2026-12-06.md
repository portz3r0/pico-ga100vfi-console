# Fuse Console vs darkmaniac7/cmp170hx-8gb-vfi-tools (CiMP) — gap analysis & improvement plan

Date: 2026-12-06. Sources: our GitHub console fork (remote `fork`, main @ 37b7813),
CiMP repo README @ 6cd5807 (2026-12-05, "8-card native A100 verified"), Allspark guide
(= their `docs/ALLSPARK.md`, same Petri Krohn document we hold).

CiMP is the strongest independent lab on this exact stack: same base tooling
(dalzyu/pico-ga100vfi @ e1ebd97), 12 firmware patches, a guarded OTP burner, and — unlike
everyone else — **8/8 cards converted end-to-end to native A100 80GB in software**
(972 SMs, 640 GiB HBM ECC, Gen4, verified under unmodified stock nvidia-open).
Their work is MIT, upstream-intended, and partly *silicon-verified* — high trust tier.

## What we already match (do not re-file these)

| Capability | CiMP | Ours |
|---|---|---|
| Card-own VRM profile restored per shot | patch 0001 | yes (`pwmvid.c` PROFILE + capture-before-shot) |
| Poison-safe classify (0xBADF/0xBAD0, stop reading) | patch 0005 | yes (`classify.py` checks 3–4) |
| EN_SW_OVERRIDE read-only unless asked | patch 0005 | yes (`write=True` opt-in) |
| `Bar0.wr32` single aligned store | patch 0012 | yes (`bar0.py:102`) |
| Die-ID card binding (rows 8–15) | `DIE_DUMP` launcher gate | yes (console `DIE_ID_ROWS` + `read_die_id`) |
| Guarded burn, typed arm phrase, fail-stop | TTY-only, `--step`, no `--yes` | yes + queue order invariants they lack (PLM-first, IFF-last) |
| Burn journal + queue prune | atomic journals | fsync'd journal + serial-tagged VERIFY-OK prune |
| Web GUI / remote operation / self-update / support bundle | — | ours only |
| Per-die proposed-burn derivation, saved-dump browser, stock baseline | offline `fuseplan.html` only | ours is live in the console |

## Confirmed gaps (grep-verified absent in our tree)

### P0 — safety & correctness of every hunt (cheap, do first)

1. **Sentinel/near-miss rule.** Their outcome ladder: `hit` = DSOV 0 but a check fails
   (classically mask `0xFFFFFEFE`) is *close, not burnable*; "count a real DSOV flip only
   when the privilege mask is nonzero" — one card gave ~600 fake hits at `0xFFFFFEFE`, and
   one sense on such a shot poisoned the controller. Our classify has 5 checks; we do not
   special-case `0xFFFFFEFE` as a named non-goal class, and we have no `--continue-sent0`
   analog (their lab: a sentinel-0 frame came *one step before* the real hit on 2 cards —
   ending the boot on sentinel loses the hit). **Fix:** add sentinel class + continue flag.

2. **First-shot-of-boot rule.** Their universal finding: the first shot after park/handback
   lands 26–40 mV shallower (PWM-VID vs PMBus rail start); none of their 12 goldilocks was a
   first shot. Runner *never scores* the first shot. We have no skip/ledger → our adaptive
   model is being fed mis-deep data points at boot boundaries. **Fix:** skip+label first
   shot per boot in the campaign engine; expose `--first-shot`/`PARK_EACH` mode.

3. **Per-boot shot & loss budget.** Their cap: ~200–450 shots/boot, ~150 lost/boot, counted
   in a state-dir ledger (community: nothing hits after ~500 on one boot). We only have
   `SEED_MAX_SHOTS=16` for the adaptive seed. **Fix:** per-boot ledger + hard stop.

4. **Shot-ran verification.** Their every-shot check: reply must show `pwd=1` and
   `e1=0xc2fa`, because a write-locked controller *ACKs dip writes and discards them* →
   phantom "under" results poison the map. Verify our serial reply path enforces this; add
   a `no_dip` class if not.

5. **Park-before-config-read discipline + rail check.** Their tools: park holds NVVDD at
   stock under PMBus, checks `READ_VOUT` before pulsing PEX_RST or touching config space;
   a crashed GA100 under its own PWM-VID asks ~0.3 V floor → every PEX_RST brown-outs it,
   and CRS from a half-booted card can freeze an Intel root complex forever (3 host freezes
   explained). We have `rescue_baseline*` tools but the console's live/poll path should
   gate config reads on `READ_VOUT ≥ 500 mV`.

6. **Cold-cycle verification.** Their `cimp cycle`: WOL/IPMI power cycle, verify
   `/sys/kernel/random/boot_id` *changed* + fresh uptime before trusting the next boot.
   Our `/api/system/reboot` does not verify boot_id, and per the console notes even falls
   back to `systemctl reboot` when wakealarm is unwritable (warm reboot!). "Cold cycle"
   is load-bearing for the LnkCap2 latch and GFW state — **verify or lie, never both.**

### P1 — hunt throughput (their biggest wins, needs bench time)

7. **push2 firmware: on-time release + fail-closed timeline.** PEX_RST released by a primed
   hardware alarm from SRAM (on-time from the first shot of a boot), card kept in reset on
   any failed step, refusal of any shot with a PMBus write in flight across the release
   (the ~47 µs/write trap; a write crossing t=0 releases up to 60 µs late and silently
   shifts the whole timing map). This is the discipline their whole SWEET_SPOT strategy
   assumes. Our firmware has no alarm-primed release (grep: no `alarm`). Port patches
   0006–0010.

8. **push3: PMBus write across reset release.** The overlap edge — rail held low *through*
   the release. Finished card E when nothing else worked (13 shots to goldilocks). Port
   patch 0011; docs/PUSH3.md has the safety argument + BOOTSEL trap.

9. **POISON_RESET: 100 ms PEX_RST recovery in-boot.** Clears a poisoned fuse controller once
   GFW is ready: poison costs seconds instead of a power cycle (64/64 cleared on their
   card C). Massive campaign throughput for stubborn cards. Port as runner flag + console
   campaign option.

10. **Hunter phases + tally.** `train → readmap → init → slow → dwell → overlap` with per-cell
    tallies (GFW/DSOV/CRC/mask/sentinel counts, edges, first-shot excluded) feeding the next
    phase; CRC-as-compass decoding (`0x57`=block0 failed, `0x75`=block2, `0x77`=both).
    Plus their **re-burn recipe**: on an *already-burned* card needing one more record, the
    single slow dip at real-trough 309–322 mV hit 4 cards in 2–3 shots — and do NOT reuse
    the first-unlock recipe (a burned card gave 500 "under"s with the train that hit before).
    Our console has adaptive hunting; this is a stronger, lab-validated planner. Wire their
    `goldilocks_hunt.py` strategy as a campaign mode (it's stdlib-only, MIT).

11. **Temperature gate + fan cue.** Band-gate (hits at ~36–40 °C from the controller's own
    READ_TEMP1; 47–49 °C = every shot lost; temp is a gate, not a knob). STALE-flagging
    panel + human fan cue. Our console has none of this in the hunt path.

12. **Trace/calibration loop.** Debug firmware (ADC on GP26/GP42) + NVVDD probe → two shallow
    shots calibrate the per-card command-vs-trough offset (regulator undershoots 39–60 mV,
    steady within a card). "Aim by the real trough, not the command." Add a calibration
    wizard to the Glitch tab; store per-card offset in the card profile.

### P2 — burn & conversion pipeline

13. **Dual-engine plan cross-check.** They compute each FF word twice — Python planner and
    an independent JS `fuseplan` — and refuse to burn on disagreement; their offline planner
    matched the burned records on all 7 lab cards. Vendor `tools/fuseplan` as the second
    engine for our proposed-burns panel (we currently derive once from `pd[]` targets).

14. **burnstate gating with owed-verify.** Persistent bench-wide state: after any burn
    `verify_required` stays set until cold-cycle + post-burn capture + no-op check pass;
    identity anchored to *physical NICs* (`addr_assign_type==0`) so you cannot burn at the
    wrong bench, and profile/endpoint/IP can never re-anchor it. We prune queues well but
    have no cross-restart "you owe a verification" gate. Natural fit for our journal.

15. **A100 conversion kit automation.** `fetch-kit` with pinned SHA-256 (signed HPE ROM
    `92.00.A0.00.03`, nvflashk-k4), die-ID-bound stock VBIOS+InfoROM backup *before* any ID
    change, `IMG` PCI device-ID sync (0x20C2→0x20B5), InfoROM EEN/ECC patch with full
    readback verify, and Stage-7 **recovery-mode auto-detect + flash** when `10de:20b5`
    appears unbootable. Our console already does ECC-patch + nvflash flows; add kit pinning,
    die-ID-bound backups, and the recovery-mode POST-verify loop. (Their OC payload: ROM
    offset `0x46F77` → `18 FC E8 03`.)

16. **HBM bad-block triage.** `cimp mem`: parse memtest_vulkan/cuda_memtest logs → 64 KiB /
    256 KiB / 2 MiB retirement ranges. Read-only, standalone (`tools/mem/badblk_plan.py`).
    Cheap console endpoint + page; complements our ECC work.

17. **Post-burn boot enablement.** `tools/pcie/`: systemd boot service — driver RM-walk to
    Gen3, seven E1 PHY writes (single 32-bit stores, refuses if `OPT_PCIE_BOOT_GEN23_DIS`
    still set or DSOV bit0 reads 0), one retrain to Gen4, crash-loop guard. And
    `driver/fb-geometry-80g.patch` (80 GiB iff the card's own masks show 10/12 FBPs, kill
    switch `CmpFbGeometry=0`). We burn these fuses but leave the daily-driver enablement to
    hand notes — ship it as a one-click "install boot enablement" from the Drivers tab.

18. **Mutation-tested burn guards.** `tests/burn_mutants.py` + `tools/hostsim` (90 checks of
    the firmware shot timeline) + fake Pico/VRM/card/bench offline tests. Our suite has a
    large pre-existing failure baseline and no mutation checks — for a burner, mutants are
    the right tool. At minimum: mutate-and-fail tests for our arm/guard chain.

### P3 — process & docs

19. **AGENTS.md as an operator contract.** Theirs defines an agent that runs the bench with
    hard rails (never burns — `NO_ON_HOLD=1`, burner refuses non-TTY; shows first dry run
    before any `--execute`; stops on any hold/poison/unknown outcome; cites run-log for every
    claim; journals everything). Ours (repo AGENTS.md) is dev-facing. Add a bench-operator
    contract; our console API + their rules = same night-shift story we already want.
20. **Walkthrough/RECOVERY/KNOWN_ISSUES with screenshots** — every banner and refusal has a
    doc; ours is USER-GUIDE + scattered evidence. Their `docs/walkthrough/` pattern is worth
    mirroring.

## Reconciliation items (both sides must agree before burn)

- **DEVIDB value:** Allspark §4 shows A100-40GB target `0x20f1`; CiMP burns
  `DEVIDA=0x20B5, DEVIDB=0x20F5` on its 8GB→80GB conversions and ships working vGPU-path
  kits. CiMP's value is silicon-verified on 8 cards; Allspark's 40GB note is a different
  target. Use `0x20F5` for 80GB conversions; re-verify against their `FUSES.md` before our
  next DEVID burn, and record the source in the burn plan.
- **Our `GFW_BOOT=0x1` reading (Allspark Part 8) matches CiMP's poison rules:** treat as
  non-proof of wedge; FB trained + BAR0 responsive is the real signal. Keep.
- Their first-shot/temperature/poison findings **supersede** nothing we hold that contradicts
  them, but should be added to `nvidia-cmp170hx-unlock-reference` as dated entries.

## Suggested order of attack

1. P0 items 1–6 — one task each, offline-testable, no bench time. (Sentinel class,
   first-shot skip, per-boot ledger, no-dip check, rail-gated config reads, honest cold
   cycle.) ~1 week of agent tasks.
2. Firmware port of push2 + POISON_RESET (items 7, 9) on the HP bench; push3 behind a build
   flag (item 8). Their `tools/hostsim` can be reused to validate the ported timeline.
3. Hunter-phases campaign mode (item 10) + trough calibration (item 12) on our next
   stubborn card — this is where CiMP's method pays for itself.
4. Dual-engine cross-check (13) + burnstate gating (14), then conversion kit + boot
   enablement (15, 17) as the "one-button A100" arc we already started with the ECC patch.

Borrow-don't-fork note: their firmware changes are `git am` patches against the same
upstream base we track — pull them as patches onto our `main`, keep our console layers
on top, and attribute per patch file (MIT). Their tools are stdlib-Python; vendoring
`fuseplan`, `mem/`, `pcie/`, `hunter/` keeps license headers.
