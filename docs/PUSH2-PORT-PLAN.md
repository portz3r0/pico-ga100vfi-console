# PUSH2/PUSH3 port plan (bench session required)

Status: BLOCKED on manual firmware merge — do NOT flash any build produced by
blind fuzz-merging these patches. 0004 (timing telemetry) is ported and
build-verified (fw=lab-psr1-timing1, both variants, 2026-12-06).

## What
Port the CiMP timing series on top of our diverged `firmware/pwmvid.c`
(ours has the card-own VRM capture `k`/`K` commands and their base does not —
this is why 166 lines differ from their patch base e1ebd97 and most hunks
fail to apply):

| Patch | Content | Apply status (fuzz=3, docs stripped) |
|---|---|---|
| 0006 | release PEX_RST from a hardware alarm at exactly t=0 | 17/37 hunks FAILED |
| 0007 | `u` always re-writes + reads back 0x13/0x46 | small; failed on context (we have a variant) |
| 0008 | lab knobs: fast subsets, reset lead, dither, hold | not attempted (needs 0006) |
| 0009 | **push2**: RAM release handler, primed alarm, fail-closed timeline | 3/4 hunks FAILED — this is the core |
| 0010 | host: passive_snapshot stops at 0xBAD0 / busy FUSECTRL | check against our ported passive_snapshot.py |
| 0011 | **push3**: a PMBus write may run across the release | small delta on push2 |

Reference tree: `~/nvidia/cimp-ref` (clone of the repo; patches in
`firmware/*.patch`, method docs `docs/PUSH3.md`, `docs/MEASUREMENTS.md`,
`docs/METHOD.md`).

## Why it matters
push2 gives on-time PEX_RST release from the first shot of every boot and a
fail-closed timeline (card stays in reset on any failed step); push3 opened a
fault window their lab could not otherwise reach (card E: goldilocks on shot
13). Our current firmware releases reset in-line — the whole SWEET_SPOT
hunting strategy assumes the alarm discipline.

## Port procedure (bench session on HP, ~half a day)
1. `git checkout -b push2 cimp-timing`. Read our `shot timeline` section of
   pwmvid.c end-to-end first; map each 0006+0009 hunk to our equivalent by
   function, not line number. Their series assumes 0004 telemetry — present.
2. Merge order: 0006+0009 squashed mentally into one rewrite of the
   release/reset path (0009 replaces 0006's handler with the RAM one; porting
   0009's INTENT onto our code is cleaner than stacking both patch texts),
   then 0008 knobs only where they touch the same functions, then 0007 (check
   whether our `u` already re-writes 0x13/0x46 with readback — if yes, skip).
3. **Keep our VRM profile capture/restore intact** (`k`/`K`, restore after
   every shot): CiMP's base lacks it; a merge that drops it silently rewrites
   the author's transient-response table onto every card we touch.
4. Build both variants; the serial marker must become `fw=lab-psr1-push2`
   (+`-debug`) — preflight trust signal.
5. Run their host simulation against our tree:
   `~/nvidia/cimp-ref/tools/hostsim/run.sh ~/nvidia/pico-ga100vfi <push2-base>`
   (90 checks of the shot timeline; expects their patch stack, so expect
   failures on our `k`/`K` additions — judge only the release-timing checks).
6. Run their host unit tests: `(cd host && python3 -m unittest
   test_classify test_passive_snapshot test_serial_response)` — extend with
   any push2 reply fields (release slip telemetry).
7. Bench-verify on HP **with a sacrificial/known card, no fuses armed**:
   20 shots, confirm every reply shows release at t=0 by the alarm, the
   no-write-in-flight refusal behaves, poison and lost-link recovery work,
   and the fail-closed step pins reset (measure PEX_RST with a scope or the
   timing_controls.py diagnostic from their tools/diag/).
8. Only then consider push3 (0011) as a build-flag variant
   (`-DPUSH3=ON`), never the default: it relaxes the one rule that protects
   the release timing and must be an opt-in for overlap-edge hunts.
9. Update docs/PROTOCOL.md reply grammar for any new telemetry fields and the
   fw= marker row; keep the sanitizer rules (no operator identifiers anywhere).

## Console-side follow-ups (host, no firmware risk)
* Preflight must FAIL on firmware that is not the expected push level
  (`fw=` check), mirroring their "refuse firmware without the profile
  restore patch" rule.
* POISON_RESET: a 100 ms PEX_RST pulse after GFW-ready to clear poison
  in-boot (their docs/RUNNER.md): host-side only (pulse via the pico `r/j`
  reset command); wire into the campaign poisoned-streak path as an opt-in
  before giving up on the boot. This is the single cheapest hunt-throughput
  win left.
