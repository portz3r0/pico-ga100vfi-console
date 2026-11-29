# Task board — userguide + repo sanitization (2026-11-28)

| # | Task | Agent | Status | Evidence |
|---|------|-------|--------|----------|
| 01 | Sanitize working tree (tracked + untracked dirs) per binding map, tests green | sub-agent | DONE 26e8b39 + orchestrator top-up (logs/01.log, root-owned .rom binary serial) | evidence/200-sanitize-wt.md |
| 02 | Rewrite git history (git-filter-repo, same map + author anonymization), zero leaks in any blob | sub-agent | DONE (222 commits, single neutral author, 0 blob/msg leaks, bundle backup, remote re-added; orchestrator re-sanitized 3 files agent restored from bundle) | evidence/201-sanitize-history.md |
| 03 | USER-GUIDE.md accuracy audit + end-to-end rewrite (assumptions inline, leak-free) | sub-agent | DONE 3645556 (audit table, mock-run, gate 1 justified miss, 7 inline assumptions) | evidence/202-userguide-audit.md |
| 04 | Independent verification: leak scan tree+history, test suite parity, guide claim spot-checks | sub-agent | RUNNING (gateway session 0b8fa36d, CLI exited early) | evidence/203-verify.md |
| 05 | Replace 3 screenshot blobs through ALL history revisions (pixel serial redaction) | sub-agent | DONE (rewrite applied: each PNG = 1 redacted blob in all revisions, fsck clean — orchestrator-verified; agent died on turn budget before writing gates) | evidence/204-pixredact-history.md |
| 06 | Final history pass: rename 4 ai2 paths + scrub t01-ai2 tokens (verifier-found case-variant residues) | sub-agent | RUNNING | evidence/205-t06-final-history.md |

## Binding replacement map (orchestrator-fixed, all agents use EXACTLY this)

Literal:
```
SERIAL-A  ==> SERIAL-A
SERIAL-B  ==> SERIAL-B
SERIAL-C  ==> SERIAL-C
SERIAL-D  ==> SERIAL-D
SERIAL-E  ==> SERIAL-E
REPLACE_ME       ==> REPLACE_ME
```
Regex (specific before catch-all):
```
regex:\b192\.168\.0\.15\b        ==> bench-host
regex:\b192\.168\.2\.62\b        ==> rig-1
regex:\b192\.168\.[0-9]+\.[0-9]+\b ==> example-host
regex:\bAI2\b                    ==> bench-host
regex:\bRIG2\b                   ==> rig-1
regex:\brig2\b                   ==> rig-1
regex:\bhp075\b                  ==> station-01
regex:\bHP\b                     ==> station
regex:\bpve1\b                   ==> hypervisor-1
regex:/home/operator                 ==> /home/operator
regex:\braza\b                   ==> operator
regex:\brazk\b                   ==> operator
regex:sshpass -p <pw>\b             ==> sshpass -p <pw>
```
KEEP (public, not environment identifiers): GitHub handles `portz3r0`, `dalzyu`,
`kate-land`, `JosiahWhite`, `Zagitta`; upstream URLs; dummy serial `1234567890123`;
generic `user@`, `/hive/...`, `/usr/...`, repo-relative paths.

## Orchestrator log
- 2026-11-28: recon done. Tracked leaks: 13 files (comments/docstrings/test SN fixtures). Untracked dirs in scope: evidence/, logs/, plans/, tasks/, TASKS.md. History: 214 commits, author identity + messages leak. evidence/ NOT in history (gitignored). Stash exists (WIP) — leave it, filter-repo will rewrite it.
