"""HTML GUI generator for the GA100 fuse console.

Two modes:
  static — dump data embedded inline, works anywhere (no service needed)
  live   — seed data embedded for instant paint, then fetches /api/live
           (fast pure-read probe, auto-refresh) and /api/full (all rows,
           on demand) from ga100vfi.console.service

FF-record decode uses the verified field map:
  chain = bits[4:0], iff = bit 5, block = bits[15:6], data = bits[31:16]

CLI: python3 -m ga100vfi.console.gui <dump_dir_or_json> [out.html] [--live]
"""
import json
import os
import re
import sys

STUB = {
    "live": True, "bdf": "?", "started": "?", "vendor": "0x10de", "device": "0x20c2",
    "revision": "?", "driver": "?", "fingerprint": "—", "row_count": 0,
    "nonblank_rows": {}, "status": {}, "shadow": {}, "rows": {},
    "interpretation": [], "dmesg_tail": "", "nvidia_smi": "", "hexnonzero": [],
    "ceilings": {}, "serial": None, "serial_source": "unavailable",
}


def load_dump(dump_path):
    """Load a fusedump dump.json (+ hex window from the same dir)."""
    p = os.path.abspath(dump_path)
    if os.path.isdir(p):
        cand = os.path.join(p, "dump.json")
        if not os.path.exists(cand):
            sys.exit(f"no dump.json in {p}")
        p = cand
    with open(p) as f:
        d = json.load(f)
    d.pop("hexnonzero", None)
    hexnon = []
    hw = os.path.join(os.path.dirname(p), "hex_window_0x820000.txt")
    if os.path.exists(hw):
        for ln in open(hw):
            m = re.match(r"0x([0-9A-Fa-f]+)\s+0x([0-9A-Fa-f]+)", ln)
            if m and int(m.group(2), 16):
                hexnon.append([int(m.group(1), 16), int(m.group(2), 16)])
    d["hexnonzero"] = hexnon
    # Backfill per-GPC TPC shadow keys from the hex window for dumps made
    # before the TPC keys existed. DEFECTIVE = FF-region words
    # (fd.TPC_DEFECT_FF, correct even for floorswept GPCs);
    # FFDISABLE = 0x820760 (SKU mask); DISABLE = 0x820C38 (runtime mask).
    # The window stores only non-zero words, so a covered-but-absent offset
    # means zero — treat the arrays as fully present once the window
    # reaches the last GPC word. Old dumps whose TPC_DEFECTIVE_GPC keys
    # were captured from 0x820760 are REPAIRED here from the FF words.
    sh = d.get("shadow")
    if isinstance(sh, dict) and hexnon:
        by_off = {off: val for off, val in hexnon}
        covered = max(o for o, _ in hexnon) >= 0x820C54
        try:
            from .. import fusedump as _fd
            ff = _fd.TPC_DEFECT_FF
            for g in range(8):
                sh[f"TPC_DEFECTIVE_GPC{g}"] = by_off.get(ff[g], 0 if covered else None)
                sh.setdefault(f"TPC_FFDISABLE_GPC{g}",
                              by_off.get(0x820760 + 4 * g, 0 if covered else None))
                sh.setdefault(f"TPC_DISABLE_GPC{g}",
                              by_off.get(0x820C38 + 4 * g, 0 if covered else None))
        except Exception:
            pass
        if "tpc" not in d:
            try:
                d["tpc"] = _fd.tpc_summary(sh, hexnon)
            except Exception:
                pass
    return d


HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>GA100 Fuse Console — pico-ga100vfi</title>
<link rel="icon" href="/favicon.ico">
<style>
  :root {
    --bg: #0d1117; --bg-deep: #090c10;
    --card: #151a21; --card-hi: #1a2029;
    --border: #27303b; --border-soft: #1e252d;
    /* 227b P4: --fg-subtle raised one step (#66707b measured 3.25-3.76:1 —
       below the 4.5 floor); #7d8896 measures 4.55-5.26 across the panel
       backgrounds and stays one step dimmer than --muted-foreground, so the
       hierarchy inside the existing token family is preserved. */
    --foreground: #e6edf3; --muted-foreground: #919ba6; --fg-subtle: #7d8896;
    --accent: #4cc2ff;
    --ok: #3fb950; --bad: #f85149; --warn: #d29922;
  }
  * { box-sizing: border-box; }
  html, body { margin: 0; padding: 0; }
  body { background: var(--bg); color: var(--foreground);
         font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Inter", Roboto,
                      "Helvetica Neue", Arial, sans-serif;
         font-size: 13.5px; line-height: 1.5; -webkit-font-smoothing: antialiased; }
  @media (min-width: 1200px) { .app { margin: 0 auto; } }
  .app { max-width: min(1780px, 100%); padding: 20px 22px 48px; }
  .mono { font-family: ui-monospace, "SF Mono", SFMono-Regular, Menlo, Consolas,
          "Liberation Mono", monospace; font-size: 12px; }

  /* Frozen header: the topbar stays selectable at every scroll position.
     ONE sticky element so no magic pixel offsets are needed when the topbar
     wraps taller on narrow screens. --sticktop (default 0px) is maintained
     by a ResizeObserver in the boot section so the sticky side rails (tabs,
     siderail) park below it, never over it.
     No overflow here: it must not clip the :focus-visible ring. */
  .sticktop { position: sticky; top: 0; z-index: 30; background: var(--bg); }

  /* Three-column cockpit: vertical tab rail left, panes center, status rail
     right. align-items:flex-start so each rail's sticky offset is measured
     against the row, not a stretched full-height column. */
  .layout { display: flex; align-items: flex-start; gap: 18px; }
  .content { flex: 1 1 auto; min-width: 0; width: 100%; } /* min-width:0: wide
     tables/pre blocks must not blow out the flex row */
  /* Right status rail: the livebar card lives here and stays put while the
     center column scrolls. :empty covers static (non-live) builds, where
     the placeholder substitutes nothing. */
  .siderail { flex: 0 0 360px; width: 360px; position: sticky;
              top: calc(var(--sticktop, 0px) + 8px); align-self: flex-start;
              max-height: calc(100vh - var(--sticktop, 0px) - 16px);
              overflow-y: auto; z-index: 15; }
  .siderail:empty { display: none; }
  @media (max-width: 1200px) { /* mid-width: shrink the rail so the center
     column isn't squeezed */
    .siderail { flex-basis: 300px; width: 300px; } }

  /* top bar */
  .topbar { display: flex; justify-content: space-between; align-items: flex-end;
            gap: 16px; padding-bottom: 14px; margin-bottom: 16px;
            border-bottom: 1px solid var(--border); }
  /* F1 (226): the topbar's natural width (~1516px) exceeds even 1440
     viewports, so wrap UNCONDITIONALLY — a media query left >=1001px
     overflowing. Sticky header sizes itself via the ResizeObserver-
     published --sticktop, so a taller wrapped topbar keeps the rails
     parked below it. */
  .topbar { flex-wrap: wrap; row-gap: 10px; }
  .topbar > div { flex-wrap: wrap; row-gap: 8px; }
  /* 226b (226R AREA 4): the unconditional flex-start overrode the base
     rule's pre-226 flex-end at ALL widths, visibly shifting the badge
     row against the title block on layouts that never wrap. The base
     alignment is restored as the default; only a bar that ACTUALLY
     wraps top-aligns its lines — the wrap engages exactly when the
     viewport drops below the bar's ~1516px natural width, so the same
     threshold flips the alignment (media fallback; a container query
     cannot detect wrapping itself, only width). --sticktop is published
     by the ResizeObserver on .sticktop and is alignment-agnostic: the
     rails stay parked below the header either way. */
  @media (max-width: 1515px) { .topbar { align-items: flex-start; } }

  h1 { font-size: 19px; font-weight: 700; margin: 0 0 3px; letter-spacing: -0.01em; }
  .sub { color: var(--muted-foreground); font-size: 12px; }
  .topbadge { color: var(--muted-foreground); font-size: 11.5px; border: 1px solid var(--border);
              border-radius: 99px; padding: 4px 12px; display: inline-flex; gap: 7px;
              align-items: center; white-space: nowrap; }
  /* update pill: fixed side padding so the longest state string never
     touches the border; 'available' is the only accented word (hashes
     stay muted like every other token) */
  #upd-pill { padding: 4px 14px; }
  #g-update { border-color: var(--accent); } #g-update .mbtnrow { display: flex; align-items: center; gap: 16px; margin: 0; }
  @media (max-width: 700px) { .topbadge { white-space: normal; } .topbar > div { min-width: 0; max-width: 100%; } }
  .updbest { color: var(--accent); font-weight: 600; }
  .dot { width: 7px; height: 7px; border-radius: 50%; background: var(--ok); }

  h2 { font-size: 11px; font-weight: 600; letter-spacing: .14em; text-transform: uppercase;
       color: var(--fg-subtle); margin: 30px 0 10px; display: flex; align-items: center; gap: 9px; }
  h2::before { content: ""; width: 3px; height: 13px; border-radius: 2px; background: var(--accent); }

  .card { background: var(--card); border: 1px solid var(--border-soft);
          border-radius: 10px; padding: 12px 14px; }
  .grid { display: flex; flex-wrap: wrap; gap: 10px; }
  .stat { min-width: 138px; flex: 1 1 138px; transition: border-color .15s; }
  .stat:hover { border-color: var(--border); }
  .stat .k { font-size: 10.5px; color: var(--fg-subtle); text-transform: uppercase;
             letter-spacing: .07em; }
  .stat .v { font-size: 15px; font-weight: 600; margin: 3px 0 1px; }
  .ok   { color: var(--ok); }
  .bad  { color: var(--bad); }
  .warn { color: var(--warn); }

  .verdict { border-left: 3px solid var(--bad);
             background: linear-gradient(90deg, rgba(248,81,73,.09), rgba(248,81,73,0) 55%); }
  .verdict.good { border-left-color: var(--ok);
             background: linear-gradient(90deg, rgba(63,185,80,.09), rgba(63,185,80,0) 55%); }
  .verdict.warnv { border-left-color: var(--warn);
             background: linear-gradient(90deg, rgba(210,153,34,.09), rgba(210,153,34,0) 55%); }

  /* Saved-dump view of an absent/different card: dim the dump-derived
     panels and mark the wrapper with an amber rule so stale-vs-live is
     obvious at a glance (the #dumpsrc strip names the source). */
  #dumpwrap.stale { opacity: .75; border-left: 3px solid var(--warn);
             padding-left: 12px; }

  /* 227b F7 (225-F7): browsing a saved dump must never read as live. The
     HIST paint path sets body.browsing (setHist — the single entry/exit
     point); the chrome picks up the existing amber --warn family, no new
     palette. Computed-color contract: topbar rule, tab rail edge, active
     tab marker and the live dot all flip amber while browsing and back. */
  body.browsing header.topbar { border-bottom-color: var(--warn); }
  body.browsing nav.tabs { border-right-color: var(--warn);
                            border-bottom-color: var(--warn); }
  body.browsing .tab.on { border-left-color: var(--warn);
                          border-bottom-color: var(--warn); }
  body.browsing .topbadge .dot { background: var(--warn); }

  /* 227b F6 (225-F6): ONE shared sticky 'Back to current' affordance for
     every tab (the paused Glitch face told you to press a button that only
     existed on the Fuse Explorer strip). Lives in the sticky header block,
     shown only while browsing; the #dumpsrc strip keeps its text but no
     longer carries a private duplicate button. */
  .histbar { display: none; align-items: center; gap: 10px; flex-wrap: wrap;
             border: 1px solid rgba(210,153,34,.45);
             background: rgba(210,153,34,.08); border-radius: 8px;
             padding: 6px 12px; margin-bottom: 16px; font-size: 12px; }
  .histbar.on { display: flex; }

  /* Saved-dumps history picker: one row per dump, click to browse.
     scroll-margin-top keeps the picker heading below the frozen topbar
     when openPicker() scrolls it into view (--sticktop is the topbar
     height, published by the ResizeObserver in the boot section). */
  #dumppicker { scroll-margin-top: calc(var(--sticktop, 0px) + 8px); }
  #dumplist .dumptrow { padding: 7px 12px; border-bottom: 1px solid var(--border-soft);
             cursor: pointer; }
  #dumplist .dumptrow:hover { background: var(--card-hi); }
  #dumplist .dumptrow.unreadable { cursor: default; color: var(--fg-subtle); }

  table { border-collapse: collapse; width: 100%; }
  .rcg { margin-top: 10px; } .rcg .rcw { overflow-x: auto; } .rcg .rct { width: auto; } .rcg .rct td { vertical-align: top; } .rcg .rct td:nth-child(2) { min-width: 240px; white-space: normal; }
  th, td { text-align: left; padding: 5px 10px; border-bottom: 1px solid var(--border-soft); }
  th { font-size: 10px; color: var(--fg-subtle); text-transform: uppercase; letter-spacing: .08em;
       position: sticky; top: 0; background: #10151d; z-index: 1; }
  .scroll { max-height: 430px; overflow: auto; border: 1px solid var(--border-soft);
            border-radius: 10px; background: var(--card); }
  .scroll::-webkit-scrollbar { width: 10px; height: 10px; }
  .scroll::-webkit-scrollbar-thumb { background: #2b3540; border-radius: 7px;
                                     border: 2px solid var(--card); }
  .scroll::-webkit-scrollbar-track { background: transparent; }
  tr.rowline { cursor: pointer; transition: background .1s; }
  tr.rowline:hover { background: rgba(76,194,255,.07); }
  tr.sel { background: rgba(76,194,255,.14); }
  td.reg-MAIN { color: #58a6ff; } td.reg-UNIQ { color: #bc8cff; }
  td.reg-FPF  { color: #e3b341; } td.reg-FF  { color: #39c5cf; }
  .tag { font-size: 9.5px; padding: 1px 7px; border-radius: 5px; font-weight: 600;
         border: 1px solid var(--border); color: var(--muted-foreground); letter-spacing: .03em; }
  .b-tag { background: rgba(248,81,73,.16); color: #ff8b85; border-color: rgba(248,81,73,.4); }
  .blankrow td { color: var(--fg-subtle); opacity: .4; }

  .btn { background: var(--card-hi); border: 1px solid var(--border); color: var(--foreground);
         border-radius: 7px; padding: 5px 12px; cursor: pointer; font-size: 12px; font-weight: 500;
         transition: border-color .15s, background .15s; }
  .btn:hover { border-color: #3a4551; background: #202834; }
  .btn:disabled { opacity: .45; cursor: wait; }
  .btn.on { border-color: var(--accent); color: var(--accent);
            background: rgba(76,194,255,.1); }
  input[type=text] { background: var(--bg-deep); border: 1px solid var(--border);
                     color: var(--foreground); border-radius: 7px; padding: 5px 10px;
                     font-size: 12px; width: 200px; transition: border-color .15s, box-shadow .15s; }
  /* number inputs: hide the UA spinner — in Firefox/WebKit it renders as a
     solid white square against the dark theme (looked like a broken glyph) */
  input[type=number] { -moz-appearance: textfield; appearance: textfield; }
  input[type=number]::-webkit-outer-spin-button,
  input[type=number]::-webkit-inner-spin-button { -webkit-appearance: none; margin: 0; }
  input[type=text]:focus { border-color: var(--accent); outline: none;
                           box-shadow: 0 0 0 3px rgba(76,194,255,.12); }
  select { background: var(--card-hi); border: 1px solid var(--border); color: var(--foreground);
           border-radius: 7px; padding: 4px 8px; font-size: 12px; }

  .legend { display: flex; gap: 16px; flex-wrap: wrap; margin: 0 0 8px; font-size: 11.5px;
            color: var(--muted-foreground); }
  .legend span { display: inline-flex; align-items: center; gap: 6px; }
  .sw { width: 12px; height: 12px; border-radius: 4px; border: 1px solid var(--border);
        display: inline-block; }
  .sw.on    { background: rgba(63,185,80,.25); border-color: rgba(63,185,80,.5); }
  .sw.off   { background: rgba(210,153,34,.22); border-color: rgba(210,153,34,.5); }
  .sw.dead  { background: rgba(139,90,90,.3); border-color: rgba(139,90,90,.5); }
  .sw.deadon { background: repeating-linear-gradient(45deg, rgba(248,81,73,.5) 0 3px, rgba(248,81,73,.12) 3px 6px);
               border-color: var(--bad); }

  .unit { display: inline-flex; align-items: center; justify-content: center;
          min-width: 58px; height: 46px; margin: 3px; border-radius: 8px;
          border: 1px solid var(--border); font-size: 10.5px; text-align: center;
          flex-direction: column; background: var(--bg-deep); }
  .unit b { font-size: 12.5px; }
  .unit span { opacity: .85; font-size: 9.5px; }
  .u-on  { background: rgba(63,185,80,.13); color: var(--ok); border-color: rgba(63,185,80,.4); }
  .off   { background: rgba(210,153,34,.12); color: var(--warn); border-color: rgba(210,153,34,.4); }
  .dead  { background: rgba(248,81,73,.07); color: #b0706b; border-color: rgba(248,81,73,.22); }
  .deadon{ background: repeating-linear-gradient(45deg, rgba(248,81,73,.3) 0 7px, rgba(248,81,73,.08) 7px 14px);
           color: var(--bad); border-color: var(--bad); font-weight: 700; }

  /* TPC map — per-GPC rows of 8 TPC cells (2 SM per TPC) */
  .tpcrow { display: flex; align-items: center; gap: 10px; padding: 4px 0;
            border-bottom: 1px solid var(--border-soft); flex-wrap: wrap; }
  .tpcrow:last-child { border-bottom: none; }
  .tpcglab { width: 92px; flex: none; font-weight: 600; font-size: 12px; }
  .tpcglab .gstate { display: block; font-weight: 400; font-size: 10px;
                     color: var(--muted-foreground); }
  .tpccells { display: flex; gap: 4px; flex: none; }
  .tpccell { width: 46px; height: 34px; border-radius: 6px; border: 1px solid var(--border);
             display: inline-flex; flex-direction: column; align-items: center;
             justify-content: center; font-size: 9px; background: var(--bg-deep);
             font-family: ui-monospace, Menlo, Consolas, monospace; }
  .tpccell b { font-size: 10.5px; }
  .tpccell.on   { background: rgba(63,185,80,.13); color: var(--ok);
                  border-color: rgba(63,185,80,.4); }
  .tpccell.recov { background: rgba(210,153,34,.12); color: var(--warn);
                   border-color: rgba(210,153,34,.45); }
  .tpccell.dead { background: rgba(248,81,73,.07); color: #b0706b;
                  border-color: rgba(248,81,73,.25); }
  .tpccell.goff { opacity: .45; }
  .unit, .tpccell, .tpcglab { cursor: pointer; }
  .unit:hover, .tpccell:hover, .tpcglab:hover { outline: 1px solid var(--accent); }

  /* unit audit modal */
  #auditbg { display: none; position: fixed; inset: 0; z-index: 50;
             background: rgba(4,8,14,.72); overflow: auto; padding: 36px 16px; }
  #auditbg.open { display: block; }
  #dpbg { display: none; position: fixed; inset: 0; z-index: 50;
          background: rgba(4,8,14,.72); overflow: auto; padding: 36px 16px; }
  #dpbg.open { display: block; }
  #dpbg #dumppicker { max-width: 920px; margin: 0 auto; }
  #audit { max-width: 920px; margin: 0 auto; background: var(--card);
           border: 1px solid var(--border); border-radius: 12px; padding: 16px 18px; }
  #audit h3 { margin: 0 0 2px; font-size: 15px; }
  #audit .verdictline { font-size: 12.5px; margin: 6px 0 12px; }
  #audit table { margin-top: 4px; }
  #audit td { vertical-align: top; }
  .sev0 { border-left: 3px solid var(--bad); }
  .sev1 { border-left: 3px solid var(--warn); }
  .sev2 { border-left: 3px solid #58a6ff; }
  .sev3 { border-left: 3px solid var(--border); }
  .auditclose { float: right; }
  /* suggested burns + burn queue */
  .planrow, .qrow { display: flex; align-items: center; gap: 8px; flex-wrap: wrap;
                    padding: 6px 8px; border: 1px solid var(--border-soft);
                    border-radius: 8px; margin: 4px 0; font-size: 12px; }
  .planword { display: flex; align-items: center; gap: 8px; padding: 3px 0 3px 10px;
              flex-wrap: wrap; width: 100%; }
  .qrow.qwarn { background: rgba(210,153,34,.07); border-color: rgba(210,153,34,.4); }
  .planword .psel { accent-color: var(--accent, #58a6ff); margin-right: 2px; }
  /* task 35e: proposed-burns table */
  .pbtable { margin-top: 8px; }
  /* 227b F15 (227e): at 900px the Glitch tab's plan/queue tables carry a
     min-content width (~610px of mono words + 7 columns) far above the
     squeezed center column, and on wider rail layouts that pushed the PAGE
     to 966-980px (audit F15). Same responsive family as the F1 topbar fix:
     long tokens break inside cells, and the panels scroll internally
     instead of widening the document. */
  #plan-rows, #queue-rows { min-width: 0; overflow-x: auto; }
  .pbtable th, .pbtable td { overflow-wrap: anywhere; }
  .pbtable th { font-size: 10px; text-transform: uppercase; letter-spacing: .05em;
    color: var(--fg-subtle); border-bottom: 1px solid var(--border); }
  .pbtable td { vertical-align: top; }
  .pbrow .psel { accent-color: var(--accent, #58a6ff); }
  .pbrow.pboff td { opacity: .45; }
  .pbrow.pbqueued td { opacity: .55; }
  .pbrow.pbqueued .mono { text-decoration: line-through; text-decoration-color: var(--muted-foreground, #666); }
  /* master burn plan: fixed columns, so chips, codes and buttons never
     break inside; the panel scrolls below the minimum width */
  .mptable { table-layout: fixed; width: 100%; min-width: 660px; margin-top: 10px;
             border-collapse: collapse; font-size: 13px; }
  .mptable col.c-tick { width: 34px; } .mptable col.c-row { width: 78px; }
  .mptable col.c-chg { width: 148px; } .mptable col.c-conf { width: 108px; }
  .mptable col.c-stat { width: 178px; }
  .mptable th { font-size: 12px; font-weight: 500; text-transform: none;
                letter-spacing: 0; text-align: left; }
  .mptable th, .mptable td { padding: 7px 8px; overflow-wrap: normal; }
  .mptable td { vertical-align: middle; border-top: 1px solid var(--border-soft); }
  .mptable .tag, .mptable .btn, .mptable .mpval { white-space: nowrap; }
  .mptable .mpfield { font-size: 12px; color: var(--muted-foreground);
                      overflow-wrap: anywhere; }
  .mptable .mpval { font-size: 12px; font-variant-numeric: tabular-nums; }
  .mptable .mpval span { display: inline-block; width: 46px;
                         color: var(--muted-foreground); }
  .mptable .mpstat { display: flex; align-items: center; gap: 4px 8px;
                     flex-wrap: wrap; justify-content: space-between; }
  .mptable .mpstat .btn { padding: 2px 9px; font-size: 12px; }
  .mptable .mpstat .note { flex-basis: 100%; }
  .mptable .mpsec td { background: var(--muted, #1c1c1c); padding: 8px 10px; }
  .mptable .mpsec b { font-size: 13px; }
  .mptable .mpsec span { color: var(--muted-foreground); font-size: 12px;
                         margin-left: 8px; }
  .pbrow.pbqueued.mprow td { opacity: 1; }
  .pbrow.pbqueued.mprow .mono { text-decoration: none; }
  .pbtable tr.qwarn td { background: rgba(210,153,34,.07); }
  .ok-tag { background: rgba(63,185,80,.14); color: var(--ok);
            border-color: rgba(63,185,80,.4); }
  .prop-tag { background: rgba(210,153,34,.16); color: var(--warn);
              border-color: rgba(210,153,34,.55); letter-spacing: .08em; }
  /* task 230 (owner ruling 2026-12-16): ONE color per badge class — nine
     rendered classes, nine distinct hues, legend and table share these
     EXACT classes (1:1, no legend-only tint). Text colors hold >= 4.5:1
     against --card through the tint (227b P4 law extended to chip text;
     p65 COLOR-* legs measure it in the browser). */
  .vhere-tag   { background: rgba(63,185,80,.14);  color: #3fb950;
                 border-color: rgba(63,185,80,.45); }   /* verified here */
  .velse-tag   { background: rgba(57,197,207,.14); color: #39c5cf;
                 border-color: rgba(57,197,207,.45); }  /* survived elsewhere */
  .guide-tag   { background: rgba(145,152,161,.14); color: #9198a1;
                 border-color: rgba(145,152,161,.45); } /* cool slate */
  .derived-tag { background: rgba(188,140,255,.14); color: #bc8cff;
                 border-color: rgba(188,140,255,.45); }
  .ready-tag   { background: rgba(255,123,66,.14); color: #ff7b42;
                 border-color: rgba(255,123,66,.45); }
  .queued-tag  { background: rgba(88,166,255,.14); color: #58a6ff;
                 border-color: rgba(88,166,255,.45); }
  .over-tag    { background: rgba(255,102,128,.14); color: #ff6680;
                 border-color: rgba(255,102,128,.45); }
  .unver-tag   { background: rgba(227,179,65,.14); color: #e3b341;
                 border-color: rgba(227,179,65,.45); }
  .set-tag     { background: rgba(168,158,147,.14); color: #a89e93;
                 border-color: rgba(168,158,147,.45); } /* warm neutral —
                 hue-separated from the cool guide slate (230 ruling) */
  /* record timeline */
  .tl { margin: 6px 0 2px; padding-left: 4px; }
  .tlstep { position: relative; padding: 5px 0 5px 24px; }
  .tlstep::before { content: ""; position: absolute; left: 9px; top: 0; bottom: 0;
                    width: 2px; background: var(--border-soft); }
  .tlstep:first-child::before { top: 13px; }
  .tlstep:last-child::before { bottom: auto; height: 13px; }
  .tlstep .tlnode { position: absolute; left: 2px; top: 4px; font-size: 12px;
                    color: var(--fg-subtle); }
  .s-dis .tlnode, .s-dis2 .tlnode { color: var(--bad); }
  .s-en .tlnode { color: var(--ok); }
  .s-iff .tlnode { color: var(--warn); }
  .tlst { font-weight: 600; }
  .tlst.d { color: var(--bad); } .tlst.e { color: var(--ok); }
  .tlst.n { color: var(--fg-subtle); font-weight: 400; }
  .tlive { border-top: 1px dashed var(--border); margin-top: 8px; padding-top: 8px; }
  .tlive::before { display: none; }
  .tpcstat { font-size: 11px; color: var(--muted-foreground); margin-left: auto; }
  .tpcstat b { color: var(--foreground); }
  .tpcstat .ok { color: var(--ok); } .tpcstat .warn { color: var(--warn); }
  .tpcstat .bad { color: var(--bad); }

  .bits { display: flex; flex-wrap: wrap; gap: 3px; margin: 8px 0; }
  .bitcell { width: 25px; height: 21px; display: inline-flex; align-items: center;
             justify-content: center; border: 1px solid var(--border-soft); border-radius: 4px;
             font-size: 9.5px; color: var(--fg-subtle); background: var(--bg-deep);
             font-family: ui-monospace, Menlo, Consolas, monospace; }
  .bitset { background: rgba(76,194,255,.22); color: var(--foreground);
            border-color: rgba(76,194,255,.45); }
  .bitcell.dbit { background: rgba(210,153,34,.30); color: var(--foreground);
            border-color: rgba(210,153,34,.6); }

  details { border: 1px solid var(--border-soft); border-radius: 10px; padding: 10px 14px;
            margin: 10px 0; background: var(--card); }
  summary { cursor: pointer; font-weight: 600; font-size: 12.5px; color: var(--muted-foreground); }
  summary:hover { color: var(--foreground); }
  pre { white-space: pre-wrap; word-break: break-all; font-size: 11px;
        margin: 8px 0 0; color: var(--muted-foreground);
        font-family: ui-monospace, Menlo, Consolas, monospace; }
  pre .hl { color: var(--bad); font-weight: 700; }

  .flexline { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; margin: 10px 0; }
  .pill { font-size: 11px; border: 1px solid var(--border); padding: 3px 11px;
          border-radius: 99px; color: var(--muted-foreground); font-weight: 500; }
  .pill b { color: var(--foreground); }
  .pill.okl  { border-color: rgba(63,185,80,.5); color: var(--ok); }
  .pill.okl::before { content: ""; display: inline-block; width: 7px; height: 7px;
                      border-radius: 50%; background: var(--ok); margin-right: 7px;
                      animation: pulse 2s infinite; }
  .pill.badl { border-color: rgba(248,81,73,.5); color: var(--bad); }
  .pill.warnl{ border-color: rgba(210,153,34,.5); color: var(--warn); }
  @keyframes pulse { 0% { box-shadow: 0 0 0 0 rgba(63,185,80,.5); }
                     70% { box-shadow: 0 0 0 6px rgba(63,185,80,0); }
                     100% { box-shadow: 0 0 0 0 rgba(63,185,80,0); } }
  .note { font-size: 11px; color: var(--muted-foreground); }
  #detail { margin-top: 12px; display: none; }
  .statline { display: flex; gap: 10px; flex-wrap: wrap; margin: 8px 0 0; }
  .flash { animation: flashbg 1.8s ease-out; }
  @keyframes flashbg { 0% { background: rgba(210,153,34,.4); }
                       100% { background: var(--card); } }

  /* Not sticky itself — .siderail is the sticky element now. */
  #livebar { margin-bottom: 14px;
             background: rgba(13,17,23,.92); backdrop-filter: blur(6px);
             border-color: var(--border); box-shadow: 0 4px 14px rgba(0,0,0,.35); }
  #feed { font-size: 11px; color: var(--muted-foreground); margin-top: 9px;
          max-height: 130px; overflow: auto; background: var(--bg-deep);
          border: 1px solid var(--border-soft); border-radius: 7px; padding: 8px 10px; }
  /* nvtop-style GPU monitor */
  .nvhdr { display: flex; flex-wrap: wrap; gap: 14px; align-items: baseline;
           padding: 4px 2px 10px; border-bottom: 1px solid var(--border-soft); }
  .nvname { color: #22d3ee; font-weight: 700; }
  .nvlbl { color: var(--muted-foreground); font-size: 11px; }
  .nvval { font-family: var(--mono, monospace); font-size: 12px; }
  .nvbar { display: inline-block; width: 170px; height: 8px; vertical-align: middle;
           background: var(--border-soft); border-radius: 4px; overflow: hidden; }
  .nvbar > span { display: block; height: 100%; }
  .nvdev { margin: 10px 2px; line-height: 1.8; font-size: 12px; }
  .nvplotwrap { display: flex; gap: 6px; }
  .nvy { display: flex; flex-direction: column; justify-content: space-between;
         font-size: 10px; color: var(--muted-foreground); text-align: right;
         min-width: 24px; padding: 2px 0; }
  .nvplot { position: relative; flex: 1; border: 1px solid var(--border);
            background: var(--bg-deep); }
  .nvsvg { width: 100%; height: 190px; display: block; }
  .nvlegend { position: absolute; top: 4px; left: 8px; display: flex;
              flex-direction: column; font-size: 10px; line-height: 1.5; }
  .nvx { display: flex; justify-content: space-between; font-size: 10px;
         color: var(--muted-foreground); margin: 2px 0 0 30px; }
  table.nvproc { width: 100%; border-collapse: collapse; margin-top: 12px;
                 font-size: 12px; }
  table.nvproc th { background: #16a34a; color: #04140a; text-align: left;
                    padding: 4px 8px; font-size: 11px; }
  table.nvproc td { padding: 3px 8px; border-bottom: 1px solid var(--border-soft); }
  .ocgrid { display:grid; grid-template-columns:7fr 5fr; gap:12px; align-items:start; margin-top:12px; } @media (max-width:1000px) { .ocgrid { grid-template-columns:1fr; } }
  .ocbig { font-size:48px; line-height:1.1; font-weight:300; font-variant-numeric:tabular-nums; } .ocbig small { font-size:15px; color:var(--muted-foreground); }
  .oclane { display:grid; grid-template-columns:90px 1fr 80px; gap:10px; align-items:center; margin-top:8px; font-size:12.5px; } .oclane span:last-child { text-align:right; font-variant-numeric:tabular-nums; }
  .oclane i { display:block; height:7px; border-radius:4px; background:var(--border); overflow:hidden; } .oclane i b { display:block; height:100%; background:var(--accent); }
  .ocfacts { display:grid; grid-template-columns:repeat(auto-fit,minmax(110px,1fr)); gap:12px; margin-top:16px; } .ocfacts b { display:block; font-size:19px; font-weight:500; font-variant-numeric:tabular-nums; }
  .ocf { display:grid; grid-template-columns:repeat(auto-fit,minmax(105px,1fr)); gap:8px; margin:8px 0; } .ocf label { display:flex; flex-direction:column; justify-content:flex-end; gap:4px; font-size:12px; color:var(--muted-foreground); } .ocf #oc-watts { max-width:200px; } .ocf select { width:100%; height:30px; box-sizing:border-box; } .ocf input { height:30px; } .ocf input { width:100%; box-sizing:border-box; margin-top:3px; }
  .bhead { display:flex; flex-wrap:wrap; justify-content:space-between; align-items:center; gap:12px 24px; } .bhead > div:first-child { min-width:0; }
  .bname { font-size:20px; font-weight:600; line-height:1.25; overflow-wrap:anywhere; } .bhead .note { font-size:12.5px; }
  .bacts { display:flex; flex-wrap:wrap; gap:8px; } .btn.bgo { background:var(--accent); border-color:var(--accent); color:#04121c; font-weight:600; padding:9px 18px; } .btn.bgo:hover { filter:brightness(1.08); background:var(--accent); } .btn.bgo:focus-visible { outline:2px solid var(--foreground); outline-offset:2px; }
  .bprog { margin-top:16px; font-size:12.5px; } .bprog > div { display:flex; justify-content:space-between; gap:12px; margin-bottom:6px; font-variant-numeric:tabular-nums; }
  .btrack { position:relative; display:block; height:6px; border-radius:3px; background:var(--border); } .btrack > b { display:block; height:100%; border-radius:3px; background:var(--accent); }
  .btrack > i { position:absolute; top:-3px; bottom:-3px; width:2px; margin-left:-1px; background:var(--foreground); }
  .bgrid { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(230px,100%),1fr)); gap:12px; margin-top:12px; } .bgrid > .card { margin:0; min-width:0; padding:18px; }
  .bbig { font-size:40px; font-weight:300; line-height:1.1; letter-spacing:-.01em; font-variant-numeric:tabular-nums; white-space:nowrap; } .bbig small { font-size:14px; font-weight:400; letter-spacing:0; color:var(--muted-foreground); }
  .bcap { display:flex; flex-wrap:wrap; justify-content:space-between; gap:2px 10px; margin:4px 0 10px; font-size:12.5px; color:var(--muted-foreground); }
  .brow { margin-top:16px; font-size:12.5px; } .brow > div { display:flex; justify-content:space-between; gap:10px; margin-bottom:6px; } .brow > div > span { color:var(--muted-foreground); } .brow b.v { font-weight:500; font-variant-numeric:tabular-nums; white-space:nowrap; }
  .bup { color:var(--ok); } .bdown { color:var(--warn); }
  .bcond { display:grid; grid-template-columns:repeat(4,minmax(0,1fr)); gap:16px; } @media (max-width:700px) { .bcond { grid-template-columns:repeat(2,minmax(0,1fr)); } } .bcond b { display:block; font-size:16px; font-weight:500; font-variant-numeric:tabular-nums; } .bcond span { font-size:12px; color:var(--muted-foreground); }
  .bwarn { margin-top:12px; padding:10px 12px; border:1px solid var(--bad); border-radius:6px; color:var(--bad); font-size:12.5px; }
  .bempty { padding:36px 16px; text-align:center; color:var(--muted-foreground); font-size:13px; } .bempty b { display:block; margin-bottom:4px; font-size:15px; color:var(--foreground); }
  #tab-syslog, #tab-oc, #tab-bench, #tab-stress, #tab-gpu, #tab-drivers, #tab-explorer, #tab-hbm { container-type:inline-size; }
  .tiles, .cols { display:grid; gap:12px; margin-top:12px; align-items:stretch; } .tiles { grid-template-columns:repeat(4,minmax(0,1fr)); } .cols.two { grid-template-columns:repeat(2,minmax(0,1fr)); } .cols.three { grid-template-columns:repeat(3,minmax(0,1fr)); }
  .tiles .bbig { font-size:32px; overflow-wrap:anywhere; } .tiles .bcap { margin-bottom:0; } .tiles .bcap span { overflow-wrap:anywhere; } .cols > .card { min-width:0; display:flex; flex-direction:column; } .cols > .card > .mbtnrow:last-child { margin-top:auto; padding-top:12px; }
  .gtab.still tbody tr { cursor:default; } .gtab.still td { vertical-align:top; } .gtab.still td.wide { width:100%; min-width:220px; white-space:normal; overflow-wrap:anywhere; } .gtab summary { cursor:pointer; } .slv.g { background:rgba(63,185,80,.16); color:var(--ok); }
  .gtab details, #tab-gpu details, #tab-stress details { border:0; background:none; padding:0; margin:0; } .gtab summary, #tab-gpu summary, #tab-stress summary { padding:0; font-weight:400; font-size:12.5px; color:var(--foreground); } #tab-gpu summary, #tab-stress summary { color:var(--muted-foreground); }
  #tab-explorer > .card, #tab-explorer > details, #dumpwrap > .card { margin-top:12px; } #dumpwrap > .card:first-child { margin-top:0; } #tab-explorer .verdict { font-size:12.5px; }
  #tab-explorer .stline { border:0; padding:0; } #tab-explorer .legend { margin:0 0 12px; } #tab-explorer .scroll { margin-top:10px; }
  .how { border:0; background:none; padding:0; margin:12px 0 0; } .how > summary { font-weight:400; font-size:12.5px; } .how > div { margin-top:6px; font-size:12px; line-height:1.5; color:var(--muted-foreground); max-width:95ch; }
  .units { display:grid; grid-template-columns:repeat(12,minmax(0,1fr)); gap:6px; } .units + .units { margin-top:10px; } .units .unit { min-width:0; margin:0; }
  .hdie { display:grid; grid-template-columns:minmax(0,1fr) minmax(0,1.35fr) minmax(0,1fr); gap:12px; } .hcol { display:grid; gap:12px; grid-auto-rows:1fr; align-content:stretch; }
  .hst { border:1px solid var(--st); border-radius:8px; padding:10px 12px; display:flex; flex-direction:column; gap:2px; min-width:0; } .hst .top { display:flex; justify-content:space-between; align-items:center; gap:8px; } .hst .top b { font-size:13.5px; color:var(--st); }
  .hst .big { font-size:26px; font-weight:300; line-height:1.2; font-variant-numeric:tabular-nums; } .hst .big small { font-size:13px; color:var(--muted-foreground); } .hst .sub { font-size:12px; color:var(--muted-foreground); } .hst .sub i { font-style:normal; color:var(--bad); }
  .hchip { border:1px solid var(--border); border-radius:8px; padding:12px; display:flex; flex-direction:column; min-width:0; } .hchip > div:first-child { display:flex; justify-content:space-between; font-size:13px; margin-bottom:10px; } .hgpcs { flex:1; display:grid; grid-template-columns:1fr 1fr; gap:8px; grid-auto-rows:1fr; }
  .hgpc { border:1px solid var(--border); border-radius:6px; padding:8px 10px; display:flex; flex-direction:column; justify-content:center; gap:6px; font-size:12px; min-width:0; } .hgpc > div:first-child { display:flex; justify-content:space-between; gap:6px; } .hgpc .cells { display:grid; grid-template-columns:repeat(8,minmax(0,1fr)); gap:3px; } .hgpc .cells i { height:10px; border-radius:2px; background:var(--border); } .hgpc .cells i.on { background:var(--ok); } .hgpc .cells i.dead { background:var(--bad); }
  @container (max-width:700px) { .units { grid-template-columns:repeat(4,minmax(0,1fr)); } .tpccells { flex:1 0 100%; } .tpccell { flex:1 1 0; width:auto; min-width:0; } .tpcstat { margin-left:0; } .hdie { grid-template-columns:repeat(2,minmax(0,1fr)); } .hdie .hchip { grid-column:1 / -1; order:-1; } }
  /* no container-type here: it would trap fixed dialogs inside this tab */
  #tab-glitch .field label { font-size:12px; letter-spacing:0; text-transform:none; color:var(--muted-foreground); } #tab-glitch .note { font-size:12px; line-height:1.5; }
  #tab-glitch .gbgrid { display:grid; grid-template-columns:repeat(auto-fill,minmax(132px,1fr)); gap:10px 12px; margin:12px 0; } #tab-glitch .gbgrid .field:has(select) { grid-column:span 2; } #tab-glitch .gbgrid input, #tab-glitch .gbgrid select { width:100%; box-sizing:border-box; }
  #tab-glitch input[type=number], #tab-glitch input[type=text], #tab-glitch select { height:30px; box-sizing:border-box; } #tab-glitch #gb-row { width:300px !important; max-width:100%; } #tab-glitch #cq-row { width:200px; } #tab-glitch #cq-value { width:170px !important; }
  #tab-glitch .checkline { flex-wrap:wrap; }
  #tab-glitch .gbmid { align-items:center; } #tab-glitch .gbmid:has(.field) { align-items:flex-end; } #tab-glitch .gbline { margin-top:14px; padding-top:14px; border-top:1px solid var(--border-soft); }
  #tab-glitch .rules { margin:6px 0 0; font-size:12px; max-width:95ch; } #tag-legend > details { border:0; background:none; padding:0; margin:0; } #tag-legend summary { display:flex; align-items:center; gap:6px; } #tag-legend .tag { margin:3px 0; }
  #tab-glitch .dangerstrip { font-size:12px; line-height:1.55; color:var(--foreground); }
  .actrow { display:grid; grid-template-columns:minmax(0,1fr) auto; gap:8px 16px; align-items:center; } .actrow .mbtnrow { margin:0; display:flex; flex-wrap:wrap; gap:8px; } .actrow a.btn { text-decoration:none; } #drv-log:empty { display:none; } #drv-log { margin-top:12px; }
  @container (max-width:900px) { .cols.three { grid-template-columns:minmax(0,1fr); } } @container (max-width:700px) { .tiles { grid-template-columns:repeat(2,minmax(0,1fr)); gap:8px; } .tiles .bbig { font-size:26px; } .cols.two { grid-template-columns:minmax(0,1fr); } .actrow { grid-template-columns:minmax(0,1fr); } }
  .slsum > button { display:flex; flex-direction:column; align-items:stretch; justify-content:flex-start; text-align:left; font:inherit; color:inherit; cursor:pointer; transition:border-color .15s; } .slsum > button:hover { border-color:#3a4551; } .slsum > button[aria-pressed=true] { border-color:var(--accent); }
  .slsum > button:focus-visible { outline:2px solid var(--accent); outline-offset:2px; } .slsum .bcap { margin-bottom:0; } .slsum h3 { margin-bottom:10px; }
  .slbar { display:grid; grid-template-columns:auto auto auto minmax(0,1fr); gap:10px 12px; align-items:end; } .slbar > label { display:flex; flex-direction:column; gap:4px; min-width:0; font-size:12px; color:var(--muted-foreground); }
  .slbar select, .slbar input { box-sizing:border-box; width:100%; height:30px; margin:0; } .slbar input[type=search] { background:var(--bg-deep); border:1px solid var(--border); color:var(--foreground); border-radius:7px; padding:5px 10px; font-size:12px; } .slbar input[type=search]:focus { border-color:var(--accent); outline:none; box-shadow:0 0 0 3px rgba(76,194,255,.12); }
  .slwrap { max-height:min(640px,68vh); margin-top:14px; } .gtab.sltab tbody tr { cursor:default; } .gtab.sltab td { padding:8px; vertical-align:top; } .gtab.sltab th { padding:7px 8px; } .sltab td.t, .sltab td.who { color:var(--muted-foreground); }
  .gtab.sltab td.msg { width:100%; white-space:pre-wrap; overflow-wrap:anywhere; font-size:12px; line-height:1.5; } .gtab.sltab td.who { max-width:170px; overflow:hidden; text-overflow:ellipsis; } .gtab.sltab tr.slday td { padding:12px 8px 6px; font-size:12px; font-weight:600; color:var(--foreground); background:none; }
  .slv { display:inline-block; min-width:52px; padding:1px 7px; border-radius:4px; text-align:center; font-size:11.5px; font-weight:600; color:var(--muted-foreground); background:var(--card-hi); } .slv.e { background:#b3261e; color:#fff; } .slv.w { background:rgba(210,153,34,.16); color:var(--warn); } .slx { margin-left:8px; color:var(--muted-foreground); white-space:nowrap; }
  @container (max-width:700px) { .slsum { grid-template-columns:repeat(3,minmax(0,1fr)); gap:8px; } .slsum > .card { padding:12px; } .slsum .bbig { font-size:26px; } .slsum .bcap { font-size:11.5px; } .slbar { grid-template-columns:repeat(2,minmax(0,1fr)); } .slbar .slfind { grid-column:1 / -1; } .sltab thead { display:none; } .sltab, .sltab tbody { display:block; } .sltab tr { display:flex; flex-wrap:wrap; gap:4px 10px; padding:8px 4px; border-bottom:1px solid var(--border); } .gtab.sltab td { padding:0; border:0; } .gtab.sltab td.msg { flex:1 0 100%; width:auto; min-width:0; } .gtab.sltab tr.slday { border:0; } }
  .stpick { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(260px,100%),1fr)); gap:12px; }
  .stpick button { text-align:left; padding:14px 16px; border:1px solid var(--border); border-radius:8px; background:none; color:var(--foreground); font:inherit; cursor:pointer; }
  .stpick button b { display:block; font-size:15px; margin-bottom:4px; } .stpick button span { font-size:12.5px; color:var(--muted-foreground); }
  .stpick button[aria-pressed=true] { border-color:var(--accent); box-shadow:inset 0 0 0 1px var(--accent); } .stpick button:disabled { cursor:default; opacity:.6; }
  .stgo { display:flex; flex-wrap:wrap; gap:12px; align-items:center; } .stgo label { font-size:12.5px; color:var(--muted-foreground); } .stgo select { margin-left:8px; }
  .btab td.n, .btab th.n { text-align:right; } .btab td { padding:9px 8px; } .btab th { padding:7px 8px; }
  #tab-oc .mbtnrow { display:flex; flex-wrap:wrap; gap:8px; margin-top:8px; }
  .ocsec + .ocsec { border-top:1px solid var(--border); margin-top:14px; padding-top:14px; }
  .gmgrid { display:grid; grid-template-columns:repeat(4,minmax(0,1fr)); gap:10px; margin:0 0 8px; } .gmcell.dbl { grid-column:span 2; } @container (max-width:900px) { .gmgrid { grid-template-columns:repeat(2,minmax(0,1fr)); } }
  .gmcell { border:1px solid var(--border); border-radius:6px; padding:8px 10px; min-width:0; }
  .gmhead { display:flex; justify-content:space-between; align-items:baseline; gap:8px; } .gmhead b { font-variant-numeric:tabular-nums; }
  .gmcell svg { display:block; width:100%; height:44px; margin:4px 0; } .gmcell polyline { fill:none; stroke:var(--gm, var(--accent)); stroke-width:1.5; vector-effect:non-scaling-stroke; }
  .gmecc { display:flex; flex-wrap:wrap; gap:2px 10px; margin-top:5px; font-size:12px; } .gmecc .note { flex-basis:100%; }
  .tb { display:inline-block; min-width:30px; padding:1px 7px; border-radius:4px; text-align:center; font-weight:600; color:#fff; }
  #gpu-banner .gtab th { white-space:normal; vertical-align:bottom; } #gpu-banner .gtab :is(th,td) { padding-left:5px; padding-right:5px; } #gpu-banner .gtab .gtnone { display:block; white-space:normal; }
  .stk { display:grid; grid-template-columns:repeat(6,28px); gap:4px; text-align:center; } .stk .tb { padding:1px 0; min-width:0; width:28px; font-size:12px; } .stk .top .tb { outline:2px solid #ff3b30; outline-offset:1px; }
  .tb.cold { background:#1f5fa8; } .tb.cool { background:#23702f; } .tb.mild { background:#e3b341; color:#1c1500; } .tb.warm { background:#b85000; } .tb.hot { background:#b3261e; }
  .c-load { color:#22d3ee; } .c-mem { color:#e879f9; } .c-pow { color:#eab308; }
  .gtsub { font-size:11.5px; margin-top:2px; } .gmcell .warn, .gmcell .bad { font-size:12px; }
  .gmproc { margin-top:8px; } .gmproc tbody tr { cursor:default; }
  .gmon-err { color: #f87171; padding: 10px; }

  /* tabs + control panels — vertical left rail; the active marker is a
     LEFT border, not the old bottom underline. */
  .tabs { display: flex; flex-direction: column; align-items: stretch;
          gap: 2px; width: 190px; flex: 0 0 190px;
          position: sticky; top: var(--sticktop, 0px);
          max-height: calc(100vh - var(--sticktop, 0px) - 16px);
          overflow-y: auto; z-index: 15; padding: 6px 0; }
  .tab { background: none; border: none; text-align: left;
         color: var(--muted-foreground);
         padding: 8px 12px; min-height: 34px; font-size: 13px; font-weight: 500;
         cursor: pointer;
         border-left: 2px solid transparent;
         border-radius: 0 6px 6px 0; transition: color .15s, background .15s; }
  .tab:hover { color: var(--foreground); background: rgba(76,194,255,.05); }
  .tab.on { color: var(--accent); border-left-color: var(--accent); }
  .tabpane { display: none; }
  .tabpane.on { display: block; }

  /* P1 mode shell: the single switch is a body class (mode-simple /
     mode-advanced) — CSS owns visibility, so the Advanced DOM is only
     HIDDEN in Simple mode, never removed: every existing JS handler and
     poller keeps running untouched. #tab-guide is NOT a .tabpane, so the
     tab-switch code never touches it. */
  #tab-guide { display: none; }
  body.mode-simple .tabs,
  body.mode-simple .tabpane,
  body.mode-simple .siderail { display: none; }
  body.mode-simple #tab-guide { display: block; }
  /* top-bar two-segment Simple | Advanced control (sits on .topbadge) */
  #modeswitch { padding: 3px; gap: 0; }
  .modeseg { border: none; background: none; color: var(--muted-foreground);
             font: inherit; font-size: 11.5px; border-radius: 99px;
             padding: 2px 10px; cursor: pointer; white-space: nowrap; }
  .modeseg:hover { color: var(--foreground); }
  .modeseg.on { background: rgba(76,194,255,.14); color: var(--accent); }
  .modeseg:focus-visible { outline: 2px solid var(--accent); outline-offset: 1px; }

  /* Narrow screens: rail collapses back to a horizontal sticky tab row with
     the bottom-border active indicator; the status rail un-sticks and moves
     up right after the tabs (tabs stay first). */
  @media (max-width: 860px) {
    .layout { flex-direction: column; }
    .tabs { flex-direction: row; width: auto; flex: none; order: -2;
            position: sticky; top: var(--sticktop, 0px); z-index: 15;
            overflow-x: auto; background: var(--bg);
            border-bottom: 1px solid var(--border); margin-bottom: 14px;
            max-height: none; padding: 0; }
    .siderail { flex: none; width: auto; position: static; max-height: none;
                order: -1; }
    .tab { text-align: center; padding: 9px 15px 8px; min-height: 0;
           border-left: none; border-bottom: 2px solid transparent;
           margin-bottom: -1px; border-radius: 6px 6px 0 0; }
    .tab.on { border-left-color: transparent;
              border-bottom-color: var(--accent); }
  }

  /* B14: one visible keyboard-focus ring on the dark theme (UA default is
     rgb(16,16,16) on #0d1117 — invisible). B16: active row of the roving
     row table while the table container holds keyboard focus. */
  .btn:focus-visible, .tab:focus-visible, .tpccell:focus-visible,
  .unit:focus-visible, #rowtable:focus-visible,
  #rowtable:focus-visible tr.rowact {
    outline: 2px solid var(--accent); outline-offset: 2px; }

  h3 { font-size: 12.5px; font-weight: 650; margin: 0 0 10px; color: var(--foreground);
       display: flex; align-items: center; gap: 8px; }
  h3::before { content: ""; width: 3px; height: 11px; border-radius: 2px;
               background: var(--muted-foreground); }
  .frow { display: flex; gap: 10px; flex-wrap: wrap; align-items: flex-end; margin: 8px 0; }
  .field { display: flex; flex-direction: column; gap: 4px; }
  .field label { font-size: 10.5px; color: var(--fg-subtle);
                 letter-spacing: .07em; }
  /* NOTE: no text-transform here — uppercase mangles µ (U+00B5) into Greek
     capital Mu (Μ), so 'pw µs' rendered as 'PW ΜS' (looked like 'PW MS'). */
  input[type=number] { background: var(--bg-deep); border: 1px solid var(--border);
                       color: var(--foreground); border-radius: 7px; padding: 5px 8px;
                       font-size: 12px; width: 92px;
                       font-family: ui-monospace, Menlo, Consolas, monospace; }
  .checkline { display: flex; align-items: center; gap: 7px; font-size: 12px;
               color: var(--muted-foreground); }
  .btn.danger { border-color: rgba(248,81,73,.55); color: var(--bad); }
  .btn.danger:hover { border-color: var(--bad); background: rgba(248,81,73,.12); }
  .btn.go { border-color: rgba(63,185,80,.5); color: var(--ok); }
  .btn.go:hover { background: rgba(63,185,80,.1); }
  .guardlist { display: flex; flex-direction: column; gap: 3px; margin-top: 8px;
               font-size: 11.5px; font-family: ui-monospace, Menlo, Consolas, monospace; }
  .guardrow { display: flex; gap: 8px; }
  .guardrow .gs { width: 14px; }
  .logbox { background: var(--bg-deep); border: 1px solid var(--border-soft);
            border-radius: 8px; padding: 10px 12px; margin-top: 10px;
            font-family: ui-monospace, Menlo, Consolas, monospace; font-size: 11px;
            max-height: 260px; overflow: auto; color: var(--muted-foreground);
            white-space: pre-wrap; }
  .chips { display: flex; gap: 8px; flex-wrap: wrap; margin-top: 10px; }
  .warnstrip { border: 1px solid rgba(210,153,34,.4); background: rgba(210,153,34,.07);
               border-radius: 8px; padding: 8px 12px; font-size: 11.5px;
               color: var(--warn); margin-top: 12px; }
  .dangerstrip { border: 1px solid rgba(248,81,73,.4); background: rgba(248,81,73,.07);
               border-radius: 8px; padding: 8px 12px; font-size: 11.5px;
               color: var(--bad); margin-top: 12px; }
  .rules { margin: 4px 0 10px; padding-left: 20px; font-size: 11.5px;
           color: var(--muted-foreground); }
  .rules li { margin: 4px 0; }
  .rules b { color: var(--foreground); }
  .ffmap { display: flex; height: 30px; border-radius: 7px; overflow: hidden;
           border: 1px solid var(--border); margin-top: 4px; }
  .seg { display: flex; align-items: center; justify-content: center;
         font-size: 9.5px; font-weight: 600; overflow: hidden; white-space: nowrap;
         letter-spacing: .03em; min-width: 0; }
  /* 227b F14: narrow segments used to hard-clip their labels mid-glyph
     ("buffer 4" -> "buffer " at 900px). The label now lives in a span that
     ellipsizes instead of clipping; the full text always rides the title. */
  .seg > span { min-width: 0; overflow: hidden; text-overflow: ellipsis;
                white-space: nowrap; padding: 0 3px; }
  .seg.occ { background: rgba(102,112,123,.30); color: #aab4bf; }
  .seg.buf { background: rgba(210,153,34,.18); color: var(--warn); }
  .seg.zone { background: rgba(63,185,80,.16); color: var(--ok); }
  .seg.smr { background: rgba(188,140,255,.16); color: #bc8cff; }
  .seg.rev { background: rgba(248,81,73,.14); color: var(--bad); }
  .seg.iff { background: rgba(248,81,73,.30); color: var(--bad); }

  footer { margin-top: 26px; padding-top: 14px; border-top: 1px solid var(--border-soft);
           color: var(--fg-subtle); font-size: 11px; display: flex; gap: 14px; flex-wrap: wrap; }

  /* P1 first-visit mode chooser: same overlay/dialog pattern as the dumps
     picker (#dpbg). Cards use a fluid wrapping row, so at <=860px they
     stack single-column with no extra media rule. The guide itself adds no
     rail, so narrow Simple mode is trivially complete. */
  #modebg { display: none; position: fixed; inset: 0; z-index: 60;
            background: rgba(4,8,14,.72); overflow: auto; padding: 36px 16px; }
  #modebg.open { display: block; }
  #modechooser { max-width: 720px; margin: 0 auto; }
  #modechooser .modehead { font-size: 15px; font-weight: 650; margin: 0 0 4px; }
  #modechooser .modesub { color: var(--muted-foreground); font-size: 12px; margin: 0 0 14px; }
  #modecards { display: flex; flex-wrap: wrap; gap: 12px; }
  #modecards > .modecard { flex: 1 1 260px; cursor: pointer; text-align: left;
            background: var(--card); border: 1px solid var(--border);
            border-radius: 12px; padding: 16px 18px; color: inherit; font: inherit; }
  #modecards > .modecard:hover { border-color: var(--accent); }
  #modecards > .modecard:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
  .modetitle { font-size: 13.5px; font-weight: 650; margin: 0 0 6px;
               display: flex; align-items: center; gap: 8px; }
  .modetag { font-size: 10px; font-weight: 600; letter-spacing: .06em;
             color: var(--accent); background: rgba(76,194,255,.14);
             border-radius: 99px; padding: 2px 8px; }
  .modedesc { color: var(--muted-foreground); font-size: 12px; line-height: 1.5; }
  #modesafe { margin-top: 14px; color: var(--fg-subtle); font-size: 11.5px; }

  /* P2 guide: stepper cards, status strip extras, glossary overlay. Colors
     ride the existing theme vars; the strip itself re-hosts #livebar (the
     real node, appendChild — never a copy), so no ids are duplicated. */
  #gsteps { display: flex; flex-direction: column; gap: 10px; margin-top: 14px; }
  .gstep { background: var(--card); border: 1px solid var(--border);
           border-radius: 12px;
           /* P4 bug-fix (capture harness): step links scrollIntoView the
              cards — keep the head below the frozen topbar (--sticktop
              pattern, same as #dumppicker above) */
           scroll-margin-top: calc(var(--sticktop, 0px) + 8px); }
  .gstep .ghead { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 10px;
                  padding: 10px 14px 6px; font-weight: 650; font-size: 13px; }
  .gnum { flex: 0 0 auto; width: 22px; height: 22px; border-radius: 50%;
          display: inline-grid; place-content: center; font-size: 11px;
          background: rgba(76,194,255,.14); color: var(--accent); }
  .gstep.g-current, .gstep.g-inprogress { border-color: var(--accent); }
  .gstep.g-current .gnum, .gstep.g-inprogress .gnum { background: var(--accent);
          color: #06131d; }
  .gstep.g-next { border-color: var(--border); }
  .gstep.g-next .gnum { background: rgba(76,194,255,.14); color: var(--accent); }
  .gstep.g-done .gnum { background: rgba(108,214,133,.16); color: var(--ok); }
  .gstep.g-locked { opacity: .7; }
  .gstep.g-waiting { opacity: .45; }
  .gstate-tag { margin-left: auto; font-size: 10.5px; font-weight: 500;
                color: var(--muted-foreground); white-space: nowrap; }
  .grev-btn { flex: none; font-size: 11px; padding: 2px 9px; }
  .grev-locked { color: var(--warn, #d9a441); }
  .gbody { padding: 2px 14px 12px 46px; font-size: 12.5px; line-height: 1.55; }
  .gstep.g-done .gbody { color: var(--muted-foreground); font-size: 12px; }
  .gbody .mbtnrow { display: flex; flex-wrap: wrap; gap: 10px;
                    align-items: center; margin-top: 10px; }
  .g1n { display: flex; flex-wrap: wrap; gap: 10px; align-items: center;
         margin-top: 10px; }
  #g1n #fulldump { font-size: 13.5px; padding: 7px 16px; }
  #gstrip2 { margin-top: 12px; display: flex; flex-wrap: wrap; gap: 10px;
             align-items: center; padding: 8px 14px; }
  /* glossary links: color-only, underline on hover only (never a rule
     cutting through a glyph mid-height) */
  a.glink { color: var(--accent); text-decoration: none; cursor: pointer;
            border-radius: 4px; }
  a.glink:hover, a.glink:focus-visible { text-decoration: underline; }
  a.glq { display: inline-grid; place-content: center; width: 15px;
          height: 15px; border: 1px solid var(--accent); border-radius: 50%;
          font-size: 9.5px; line-height: 1; vertical-align: 2px; }
  a.glq:hover { text-decoration: none; background: rgba(76,194,255,.14); }
  /* guide checkbox, unmistakable: unchecked = EMPTY ring, checked = filled
     accent with a check mark */
  .gcheck { display: inline-flex; align-items: center; gap: 8px;
            cursor: pointer; user-select: none; }
  .gcheck input[type="checkbox"] { appearance: none; -webkit-appearance: none;
            width: 16px; height: 16px; margin: 0; cursor: pointer;
            /* task-222 (owner: "the tickbox is not uniform across all
               tiles"): the box is a flex item of .gcname; the default
               flex-shrink:1 let a tight card (long name + PASS/COLUMN tags)
               squeeze it to a few px — a thin vertical bar instead of a
               square. flex:0 0 16px + min/max lock it to exactly 16x16 so
               EVERY tile renders an identical checkbox; the tags wrap
               instead of the box shrinking. */
            flex: 0 0 16px; min-width: 16px; max-width: 16px;
            border: 2px solid var(--muted-foreground); border-radius: 5px;
            background: transparent; display: inline-grid;
            place-content: center; }
  .gcheck input[type="checkbox"]:checked { background: var(--accent);
            border-color: var(--accent); }
  .gcheck input[type="checkbox"]:checked::after { content: "";
            /* task-220: a CSS-drawn checkmark (two borders of a rotated box),
               NOT a text glyph — the old content:"✓" could render as an
               emoji with variable metrics on some displays, making the
               checked box look a different size than the unchecked one.
               This is font-independent and exactly sized. */
            width: 4px; height: 8px; border: solid #06131d;
            border-width: 0 2px 2px 0; transform: rotate(45deg);
            margin-top: -2px; }
  .gcheck input[type="checkbox"]:focus-visible { outline: 2px solid var(--accent);
            outline-offset: 2px; }
  /* P2 glossary overlay: same dialog pattern as #modebg / #dpbg */
  #glossary { display: none; position: fixed; inset: 0; z-index: 60;
              background: rgba(4,8,14,.72); overflow: auto; padding: 36px 16px; }
  #glossary.open { display: block; }
  #glossarycard { max-width: 640px; margin: 0 auto; }
  .glentry { margin-top: 12px; border: 1px solid var(--border-soft);
             border-radius: 10px; padding: 10px 12px; }
  .glentry b { font-size: 12.5px; }
  .gldef { color: var(--muted-foreground); font-size: 12px; line-height: 1.5;
           margin-top: 3px; }
  .glentry.glflash { animation: glflash 1.2s ease-out 1; }
  @keyframes glflash { 0% { border-color: var(--accent);
             box-shadow: 0 0 0 3px rgba(76,194,255,.25); } }
  /* P50 'more detail' info sheet: what the Advanced views show, told IN
     Simple mode. Same overlay pattern as #glossary (read #modebg/#dpbg);
     the footer's opt-in is the only thing that may change the mode. */
  #dsheet { display: none; position: fixed; inset: 0; z-index: 60;
            background: rgba(4,8,14,.72); overflow: auto; padding: 36px 16px; }
  #dsheet.open { display: block; }
  #dsheetcard { max-width: 640px; margin: 0 auto; }
  #dsheet-foot { display: flex; gap: 8px; justify-content: flex-end;
                 margin-top: 14px; }
  /* task 71: per-feature/per-step explainer cards inside #dsheet. The
     FIRST card's sections carry the literal ids #ds-what ... #ds-why;
     every section carries the [data-section] alias. */
  .ds-feat { border: 1px solid var(--border); border-radius: 10px;
             padding: 8px 12px; margin: 10px 0; }
  .ds-feat.gc-on { border-color: var(--accent); }
  .ds-feat-h { font-weight: 600; margin-bottom: 4px; }
  .ds-feat .glentry { margin-top: 6px; }
  /* task 105 (superseded by task 163): the feature sheet's row table —
     one block per word. Task 163: the minimal sheet reuses .ds-improw as
     its location-table wrapper (the task-150 corpus exclusion carries
     over: word-table cells stay out of the visible-copy scan). */
  .ds-improw { border-top: 1px solid var(--border-soft, var(--border));
               border-radius: 6px; padding: 5px 8px; margin-top: 5px; }
  .ds-improw [data-honest="1"] { font-style: italic; }
  /* task 163: the minimal detail sheet — plain lines + the two-column
     location table (all built via textContent/createElement). */
  .dsmini { margin-top: 4px; font-size: 12.5px; }
  .dsmini th { text-align: left; font-size: 10px; text-transform: uppercase;
               letter-spacing: .05em; color: var(--muted, var(--border));
               border-bottom: 1px solid var(--border); padding: 3px 10px 3px 0; }
  .dsmini td { vertical-align: top; padding: 4px 10px 4px 0;
               border-bottom: 1px solid var(--border-soft, var(--border)); }
  .dsmini-line { margin-top: 8px; }
  /* task 164: sheet polish (owner screenshot: the sheet 'does not look
     right'). (1) The plain line is a body-tone text paragraph — the old
     .glentry box (border + gray 12px .gldef) read as a disabled text
     input. (2) The in-table fallback lines are normal readable status
     lines at body size — muted, not placeholder-gray. (3) Vertical
     rhythm: EVERY body item carries ONE consistent 8px top gap (the old
     12/5/8/0px spacing was irregular); the dialog content column stays
     the centered ~640px card (#dsheetcard max-width 640px, margin 0
     auto — verified centered at 780px and 1440px viewports), the hollow
     right half was the bordered box, not the column. */
  .dsminip { margin: 0; font-size: 13.5px; line-height: 1.5;
             color: var(--foreground); }
  .dsminihint { margin: 0; font-size: 13.5px; line-height: 1.5;
                color: var(--muted-foreground); }
  #ds-plain, #ds-table, #ds-status, #ds-source-tag, #ds-perm {
    margin-top: 8px; }
  #ds-report { display: inline-block; margin-top: 8px; }
  /* P3 guide: feature picker cards, hunt/burn faces, pass badges and the
     typed-BURN gate. Colors ride the existing theme vars; the picker's
     checkboxes ARE the P2 .gcheck style (unchecked = empty ring), with a
     disabled variant — blocked features never look selectable. */
  /* plan step: a settings list on the left, the running total and the one
     primary action on the right (designer pass, layout A) */
  #s4-body { container-type: inline-size; }
  .gplan { display: grid; grid-template-columns: minmax(0, 1fr) 300px;
           gap: 20px; align-items: start; margin-top: 14px; }
  .gplan-list { min-width: 0; }
  #gpreset-note, #gpreset-declined { font-size: 13px; margin-top: 8px; }
  .gcgroup { border: 1px solid var(--border); border-radius: 8px; padding: 0;
             margin: 0 0 14px; background: var(--bg); overflow: hidden; }
  .gcgroup-head, .gcgroup > summary { padding: 11px 16px; }
  .gcgroup-h { font-weight: 600; font-size: 14px; color: var(--foreground); }
  .gcgroup-b { color: var(--muted-foreground); font-size: 13px;
               font-weight: 400; margin-left: 10px; }
  .gcards { display: block; }
  .gcard { position: relative; display: grid; font-size: 13px;
           grid-template-columns: minmax(0, 1fr) auto; column-gap: 20px;
           align-items: start; padding: 11px 106px 11px 16px;
           line-height: 1.5; border-top: 1px solid var(--border-soft);
           overflow-wrap: anywhere; min-width: 0; }
  .gcard:hover { background: rgba(230,237,243,.025); }
  .gcmain { position: relative; min-width: 0; }
  /* the whole name-and-sentence area ticks the box */
  .gcmain .gcheck::after { content: ""; position: absolute; inset: -6px 0; }
  .gcmain .gcheck { display: flex; min-height: 21px; }
  .gcmain > :not(.gcname) { margin-left: 24px; }
  .gcside { text-align: right; color: var(--muted-foreground);
            padding-top: 1px; font-variant-numeric: tabular-nums; }
  .gcside .gcfact { color: var(--foreground); }
  .gcside .ok { font-weight: 500; }
  .gcard .gcmore { grid-column: 1 / -1; border: 0; padding: 0; margin: 0;
                   background: none; font-size: 12.5px; }
  .gcard .gcmore > summary { position: absolute; top: 5px; right: 10px;
                   padding: 6px; font-weight: 400; font-size: 13px; }
  .gcard .gcmore[open] { margin: 10px -90px 0 24px; padding-top: 10px;
                   border-top: 1px solid var(--border-soft); }
  .gcard .gcmore .note { font-size: 12.5px; margin-top: 4px; }
  .gcard .gcmore > summary:focus-visible, .gcgroup > summary:focus-visible,
  .gptech > summary:focus-visible { outline: 2px solid var(--accent);
                   outline-offset: -2px; border-radius: 6px; }
  .gcard.gc-blocked .gcname, .gcard.gc-blocked .gcbenefit { opacity: .6; }
  .gcard.gc-over { box-shadow: inset 3px 0 0 var(--bad); }
  .gcard .gcname { font-weight: 500; font-size: 14px; }
  .gplan-sum { position: sticky; top: 14px; border: 1px solid var(--border);
               border-radius: 8px; background: var(--bg); padding: 14px 16px;
               font-size: 13px; }
  .gsum-h { font-weight: 600; font-size: 14px; margin-bottom: 8px; }
  .gsum-row { display: flex; justify-content: space-between; gap: 12px;
              padding: 3px 0; color: var(--muted-foreground); }
  .gsum-row b { color: var(--foreground); font-weight: 500;
                font-variant-numeric: tabular-nums; }
  .gsum-bar { display: block; width: 100%; height: 4px; margin: 8px 0 10px;
              border: 0; border-radius: 2px; overflow: hidden;
              appearance: none; background: var(--border); }
  .gsum-bar::-webkit-progress-bar { background: var(--border); }
  .gsum-bar::-webkit-progress-value { background: var(--muted-foreground); }
  .gsum-bar::-moz-progress-bar { background: var(--muted-foreground); }
  .gplan-sum .gprimary { display: block; width: 100%; min-height: 40px;
              margin: 14px 0 8px; font-size: 14px; font-weight: 600;
              background: var(--accent); border-color: var(--accent);
              color: #06131d; }
  .gplan-sum .gprimary:hover { background: #74d0ff; }
  .gplan-sum .gprimary:focus-visible { outline: 2px solid var(--foreground);
              outline-offset: 2px; }
  .gplan-sum .note { font-size: 12px; }
  .gplan-sum .gphase-badge { margin: 8px 0 0; display: inline-block; }
  .gptech { margin: 0; border-radius: 8px; background: var(--bg); }
  .gptech > summary { font-weight: 500; font-size: 13px; }
  @container (max-width: 860px) {
    .gplan { grid-template-columns: minmax(0, 1fr); }
    .gplan-sum { position: static; }
  }
  @container (max-width: 560px) {
    .gcard { grid-template-columns: minmax(0, 1fr); }
    .gcside { text-align: left; margin-left: 24px; }
    .gcard .gcmore[open] { margin-left: 0; }
    .gcgroup-b { display: block; margin: 2px 0 0; }
  }
  .gctag { font-size: 9px; font-weight: 700; letter-spacing: .06em;
           border-radius: 99px; padding: 1px 7px; white-space: nowrap; }
  .gctag.gc-p1 { background: rgba(108,214,133,.16); color: var(--ok); }
  .gctag.gc-p2 { background: rgba(251,191,36,.16); color: #fbbf24; }
  .gctag.gc-id { background: rgba(190,140,255,.16); color: #be8cff; }  /* task 202: identity stage */
  .gctag.gc-col { background: rgba(76,194,255,.14); color: var(--accent); }
  .gctag.gc-die { background: rgba(251,191,36,.16); color: #fbbf24; }
  .gcard .gcbenefit { color: var(--muted-foreground); margin-top: 1px; }
  .gcmain .gcstate { margin-top: 2px; }
  .gcard .gccost { color: var(--muted-foreground); margin-top: 6px;
                   font-size: 11.5px; }
  .gcard .gcbudget-err { color: var(--bad); margin-top: 6px; }
  .gbudget { font-size: 12.5px; color: var(--muted-foreground); }
  .gbudget .gbleft-bad { color: var(--bad); }
  /* task 51: scarcity tiers paint with the EXISTING severity vars only */
  .gtier-comfortable { color: var(--ok); font-weight: 700; }
  .gtier-careful     { color: var(--warn); font-weight: 700; }
  .gtier-scarce      { color: var(--bad); font-weight: 700; }
  #bg-scarce { border-left: 3px solid var(--bad); padding-left: 9px;
               margin: 8px 0; }
  .gcheck.gdis { cursor: not-allowed; }
  .gcheck.gdis input[type="checkbox"], .gcheck input[type="checkbox"]:disabled {
           cursor: not-allowed; border-color: var(--border); }
  .gphase-badge { font-size: 9.5px; font-weight: 700; letter-spacing: .07em;
           border-radius: 99px; padding: 2px 8px; margin-left: 8px;
           background: rgba(251,191,36,.16); color: #fbbf24;
           vertical-align: 2px; }
  .gphase-badge.p1 { background: rgba(108,214,133,.16); color: var(--ok); }
  /* P42: Simple-mode preset chips (top of s4). Same pill geometry as the
     existing .pill family; the active chip rides the accent ring. */
  .gpreset-row { display: flex; gap: 8px; flex-wrap: wrap;
                 align-items: center; margin-top: 12px; }
  .gpreset-chip { font: inherit; font-size: 13px; color: inherit;
                  border: 1px solid var(--border); border-radius: 6px;
                  padding: 6px 14px; min-height: 34px; background: transparent;
                  cursor: pointer; transition: border-color .15s,
                  background .15s; }
  .gpreset-chip:hover { border-color: var(--accent); }
  .gpreset-chip[aria-pressed="true"] { border-color: var(--accent);
                  background: rgba(76,194,255,.14); }
  .gpreset-chip:focus-visible { outline: 2px solid var(--accent); }
  /* visible diff of a preset change: the cards that FLIP flash once */
  .gcard.gc-anim { animation: gcpick 1.1s ease-out 1; }
  @keyframes gcpick { 0% { background: rgba(108,214,133,.22); }
                      100% { background: transparent; } }
  /* P4: Advanced Feature-inventory rows are deep-link targets for the
     picker's `more details →` (#feature=<name>); flash on landing. */
  .invfeat { scroll-margin-top: calc(var(--sticktop, 0px) + 8px);
             border-left: 3px solid transparent; padding-left: 9px; }
  .invfeat.invflash { animation: invflash 1.6s ease-out 1; }
  @keyframes invflash { 0% { background: rgba(76,194,255,.22); }
                        100% { background: transparent; } }
  #burngate { display: none; position: fixed; inset: 0; z-index: 70;
              background: rgba(4,8,14,.72); overflow: auto; padding: 36px 16px; }
  #burngate.open { display: block; }
  #burngatecard { max-width: 560px; margin: 0 auto; border-color: var(--bad); }
  #burngate input[type="text"] { width: 100%; box-sizing: border-box;
              margin-top: 8px; }
  /* Simple mode: live hunt panel */
  .htiles { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(136px,calc(50% - 5px)),1fr)); gap:10px; margin:12px 0; }
  .htiles > .note { grid-column:1 / -1; }
  .htile { border:1px solid var(--border); border-radius:6px; padding:9px 12px; min-width:0; }
  .htile .k, .htile .s { font-size:11.5px; color:var(--muted-foreground); }
  .htile .v { font-size:20px; font-weight:650; font-variant-numeric:tabular-nums; margin:2px 0; }
  .hv-ok { color:var(--ok); } .hv-acc { color:var(--accent); } .hv-warn { color:var(--warn); } .hv-bad { color:var(--bad); }
  .hnow { margin:10px 0; }
  .hchart { border:1px solid var(--border); border-radius:6px; padding:10px 12px 6px; margin:0 0 10px; }
  .hchead { display:flex; flex-wrap:wrap; justify-content:space-between; gap:6px 18px; font-size:12.5px; margin-bottom:6px; }
  .hchart svg { display:block; width:100%; height:auto; }
  .hchart text { fill:var(--muted-foreground); font-size:10px; font-variant-numeric:tabular-nums; }
  .hc-grid { stroke:var(--border); } .hc-area { fill:var(--accent); opacity:.08; }
  .hc-sent, .hc-meas, .hc-temp { fill:none; stroke:var(--accent); stroke-width:1.6; stroke-linejoin:round; }
  .hc-meas { stroke:var(--ok); stroke-dasharray:6 4; } .hc-temp { stroke:#a78bfa; stroke-dasharray:4 3; opacity:.85; }
  .hchart text.hc-tl { fill:#a78bfa; } .hchart text.hc-open { fill:var(--ok); font-weight:700; }
  .hc-ring { fill:var(--ok); fill-opacity:.2; stroke:var(--ok); }
  .hlegend { display:flex; flex-wrap:wrap; gap:4px 14px; font-size:12px; color:var(--muted-foreground); }
  i.hk { display:inline-block; width:9px; height:9px; border-radius:50%; margin-right:6px; }
  i.hl { display:inline-block; width:16px; height:0; border-top:2px solid var(--accent); margin-right:6px; vertical-align:middle; }
  i.hl-meas { border-top:2px dashed var(--ok); } i.hl-temp { border-top:2px dashed #a78bfa; }
  .hscroll { max-height:max(200px,min(330px,45vh)); overflow:auto; border:1px solid var(--border); border-radius:6px; margin:0 0 10px; }
  .htable { width:100%; border-collapse:collapse; font-size:12.5px; font-variant-numeric:tabular-nums; }
  .htable th { position:sticky; top:0; background:var(--card-hi); text-align:left; font-weight:600; color:var(--muted-foreground); }
  .htable th, .htable td { padding:7px 12px; white-space:nowrap; border-bottom:1px solid var(--border); }
  .hb { display:inline-block; padding:1px 8px; border-radius:4px; border:1px solid var(--border); font-size:11.5px; }
  .hk-open { background:var(--ok); } .hk-close { background:var(--accent); } .hk-some { background:#a78bfa; }
  .hk-none { background:#7d8794; } .hk-strong { background:var(--warn); } .hk-unread { background:var(--bad); }
  .hd-open { fill:var(--ok); } .hd-close { fill:var(--accent); } .hd-some { fill:#a78bfa; }
  .hd-none { fill:#7d8794; } .hd-strong { fill:var(--warn); } .hd-unread { fill:var(--bad); }
  .hb-open { color:var(--ok); border-color:var(--ok); } .hb-close { color:var(--accent); border-color:var(--accent); }
  .hb-some { color:#a78bfa; border-color:#a78bfa; } .hb-strong { color:var(--warn); border-color:var(--warn); }
  .hb-unread { color:var(--bad); border-color:var(--bad); }
  .flive { border:1px solid var(--border); border-radius:6px; padding:12px 14px; margin:10px 0; max-width:760px; background:var(--card); }
  .fhead { display:flex; flex-wrap:wrap; justify-content:space-between; align-items:baseline; gap:2px 16px; } .fhead b { font-size:14px; } .fhead .note { font-variant-numeric:tabular-nums; }
  .ftext { margin-top:4px; }
  .fsteps { list-style:none; margin:10px 0; padding:0; font-size:12.5px; }
  .fsteps li { display:grid; grid-template-columns:18px minmax(0,1fr) max-content; gap:8px; padding:5px 0; border-top:1px solid var(--border-soft); }
  .fsteps li:last-child { border-bottom:1px solid var(--border-soft); }
  .fsteps li > :first-child { color:var(--ok); } .fsteps .now > :first-child { color:var(--accent); } .fsteps .now { font-weight:600; }
  .fsteps li > :last-child { color:var(--muted-foreground); font-variant-numeric:tabular-nums; font-weight:400; }
  .flive progress { width:100%; height:8px; margin:6px 0; accent-color:var(--accent); }
  .logbox.done { background:none; border:0; padding:0; max-height:none; overflow:visible; font:inherit; color:inherit; white-space:normal; }
  .fdone { border-left:3px solid var(--ok); } .fdone.bad { border-left-color:var(--bad); color:inherit; }
  .fdone dl { display:grid; grid-template-columns:max-content minmax(0,1fr); gap:4px 14px; margin:8px 0; font-size:12.5px; } .fdone dt { color:var(--muted-foreground); } .fdone dd { margin:0; overflow-wrap:anywhere; }
  .flive pre { margin:6px 0 0; font-size:11.5px; white-space:pre-wrap; overflow-wrap:anywhere; max-height:260px; overflow:auto; } .flive details { margin-top:8px; }
  .act-card { width:min(760px,calc(100vw - 24px)); box-sizing:border-box; display:flex; flex-direction:column; max-height:min(760px,calc(100vh - 32px)); }
  .act-head, .act-sub { display:flex; flex-wrap:wrap; justify-content:space-between; align-items:center; gap:4px 16px; }
  .act-head h3 { margin:0; } .act-sub { margin:6px 0 8px; }
  #ab-log { overflow:auto; min-height:120px; overflow-anchor:none; border-top:1px solid var(--border); }
  .act-day { position:sticky; top:0; z-index:1; background:var(--card); padding:12px 4px 6px; font-size:12px; font-weight:600; color:var(--muted-foreground); }
  #ab-log .act { margin:0; padding:0; border:0; border-bottom:1px solid var(--border); border-radius:0; background:none; }
  #ab-log .act summary { display:flex; align-items:baseline; gap:10px; padding:7px 4px; margin:0; cursor:pointer; list-style:none; font-size:13px; font-weight:400; }
  .act summary::-webkit-details-marker { display:none; }
  .act summary:hover { background:var(--card-hi); }
  .act-t { color:var(--muted-foreground); font-variant-numeric:tabular-nums; font-size:12px; flex:none; }
  .act-dot { width:8px; height:8px; border-radius:50%; flex:none; background:#7d8794; }
  .act-dot.act-ok { background:var(--ok); } .act-dot.act-warn { background:var(--warn); } .act-dot.act-bad { background:var(--bad); }
  .act-m { min-width:0; overflow-wrap:anywhere; } .act-i { color:var(--muted-foreground); margin-left:10px; } .act-m b { color:var(--foreground); font-weight:600; }
  .act-n { font-size:11.5px; color:var(--muted-foreground); }
  .act pre { margin:0 4px 10px; padding:8px 10px; background:var(--card-hi); border-radius:4px; white-space:pre-wrap; overflow-wrap:anywhere; font-size:11.5px; }
  .stline { display:flex; flex-wrap:wrap; align-items:baseline; gap:4px 18px; padding:8px 12px; border:1px solid var(--border); border-radius:6px; font-size:12.5px; }
  .sti { min-width:0; overflow-wrap:anywhere; } .stk { color:var(--muted-foreground); font-size:11.5px; }
  .gtwrap { overflow:auto; max-height:420px; }
  .gtab { width:100%; border-collapse:collapse; font-size:12.5px; font-variant-numeric:tabular-nums; }
  .gtab th { position:sticky; top:0; background:var(--card); text-align:left; font-weight:600; color:var(--muted-foreground); }
  .gtab th, .gtab td { padding:6px 6px; white-space:nowrap; border-bottom:1px solid var(--border); }
  .gtab tbody tr { cursor:pointer; } .gtab tbody tr:hover, .gtab tr.on { background:var(--card-hi); } .gtab tr.on td:first-child { box-shadow:inset 3px 0 0 var(--accent); }
  .gtbtn { all:unset; cursor:pointer; } .gtbtn:focus-visible { outline:2px solid var(--accent); outline-offset:2px; }
  .gtmore { padding:8px 10px 0; font-size:12.5px; } .gtmore > span { margin-left:14px; white-space:nowrap; }
  #status .sth { border:0; padding:0; margin:0; background:none; font-size:12px; color:var(--muted-foreground); } #status .sth > summary { font-weight:400; font-size:12px; } .sth[open] { flex-basis:100%; } .sth summary { cursor:pointer; } .sth b { color:var(--foreground); margin-right:6px; }
  /* left vertical nav + shared status strip */
  .tabs { flex-direction: column; flex: 0 0 190px; width: 190px; gap: 4px;
          border-right: 1px solid var(--border); border-bottom: none;
          padding: 8px 6px; align-self: stretch; }
  .tab { width: 100%; text-align: left; border-left: 2px solid transparent;
         border-radius: 6px; }
  .tab.on { border-left-color: var(--accent); background: var(--card-hi); color: var(--accent); }
  .tab small { display:block; font-size:10px; color:var(--fg-subtle); font-weight:400; margin-top:1px; }
  .tab.on small { color:var(--muted-foreground); }
  #newStatusStrip { display:grid; grid-template-columns:repeat(auto-fit,minmax(200px,1fr));
                    gap:10px; margin:0 0 14px; }
  #newStatusStrip .card { padding:10px 14px; }
  #newStatusStrip .k { font-size:10.5px; text-transform:uppercase; letter-spacing:.6px; color:var(--fg-subtle); }
  #newStatusStrip .v { font-size:14px; font-weight:650; margin-top:2px; }
  #newStatusStrip .s { font-size:11.5px; color:var(--muted-foreground); margin-top:2px; }
</style>
</head>
<body class="mode-simple">
<div class="app">
  <div class="sticktop">
  <header class="topbar">
    <div>
      <h1>GA100 Fuse Console</h1>
      <div class="sub mono" id="meta"></div>
    </div>
    <div style="display:flex; align-items:center; gap:10px">
      <span class="topbadge" id="upd-pill" title="console version vs GitHub (checked on load and every 10 min)">version: …</span>
      <button class="topbadge" id="upd-apply" style="display:none;cursor:pointer;border:1px solid var(--border,#555);background:none;color:inherit;font:inherit"
         title="Install the new version and restart the console">⬆ Update</button>
      <a class="topbadge" href="#" id="dumpsbtn" style="text-decoration:none"
         title="Browse saved dumps of this or any other card — never shown by default">Saved dumps</a>
      <span class="topbadge" id="modeswitch" role="group" aria-label="console mode">
        <button class="modeseg" id="modeseg-simple" type="button" aria-pressed="true"
           title="Guided mode: step-by-step unlock, expert panels hidden (never removed)">Simple</button>
        <button class="modeseg" id="modeseg-advanced" type="button" aria-pressed="false"
           title="Full expert console: all five tabs and the live status rail">Advanced</button>
      </span>
      <a class="topbadge" href="/api/support_bundle" style="text-decoration:none"
         title="Download everything a support case needs as one file: console and system logs, card scans, overclock and test results, driver and computer details. It contains serial numbers and names. Passwords, wallets and tokens are masked.">Support bundle</a>
      <button class="topbadge" id="coldbootbtn" style="cursor:pointer;border:1px solid var(--border,#555);background:none;color:inherit;font:inherit"
         title="Full power-off 60 s then RTC re-power — the only true card cold cycle (a warm reboot keeps the card powered)">⏻ Cold reboot — power off &gt;= 60 s</button>
      <span class="topbadge" id="coldcycle" style="display:none"></span>
      <button class="topbadge" id="abtn" style="cursor:pointer;border:1px solid var(--border,#555);background:none;color:inherit;font:inherit"
         title="Session history: every console action (campaigns, burns, driver ops, reboots, flashes) with its outcome — persisted across restarts">📜 Activity</button>
      <div class="topbadge"><span class="dot"></span>pico-ga100vfi · live console</div>
    </div>
  </header>
  <!-- 227b F6: the ONE shared 'Back to current' affordance (sticky header
       block, visible on EVERY tab while browsing; setHist shows/hides it —
       see .histbar CSS). The #dumpsrc strip keeps its text but lost its
       private duplicate button. -->
  <div id="histbar" class="histbar" role="status">
    <b class="warn">⏸ paused: browsing saved dump</b>
    <span class="note" id="histbar-label">view frozen — live data paused; press Back to current first</span>
    <button class="btn" id="histback" type="button">← Back to current</button>
  </div>
  <div id="keeppower" class="histbar" role="alert">
    <b class="bad">Keep the power on</b>
    <span class="note" id="keeppower-text"></span>
  </div>
  </div>
  <div class="layout">
  <nav class="tabs" role="tablist" aria-label="console views">
    <button class="tab on" role="tab" id="tabbtn-explorer" aria-controls="tab-explorer"
            aria-selected="true" tabindex="0" data-tab="explorer">Fuse Explorer<small>die map · fuses · raw readout</small></button>
    <button class="tab" role="tab" id="tabbtn-glitch" aria-controls="tab-glitch"
            aria-selected="false" tabindex="-1" data-tab="glitch">Glitch &amp; Burn<small>campaign · burn queue</small></button>
    <button class="tab" role="tab" id="tabbtn-drivers" aria-controls="tab-drivers"
            aria-selected="false" tabindex="-1" data-tab="drivers">Drivers<small>driver management</small></button>
    <button class="tab" role="tab" id="tabbtn-gpu" aria-controls="tab-gpu"
            aria-selected="false" tabindex="-1" data-tab="gpu">GPU Info<small>identity · audit</small></button>
    <button class="tab" role="tab" id="tabbtn-oc" aria-controls="tab-oc"
            aria-selected="false" tabindex="-1" data-tab="oc">Overclock<small>core · power · memory clock</small></button>
    <button class="tab" role="tab" id="tabbtn-bench" aria-controls="tab-bench"
            aria-selected="false" tabindex="-1" data-tab="bench">Benchmark<small>compute · memory · PCIe</small></button>
    <button class="tab" role="tab" id="tabbtn-stress" aria-controls="tab-stress"
            aria-selected="false" tabindex="-1" data-tab="stress">Stress test<small>memory test · full load</small></button>
    <button class="tab" role="tab" id="tabbtn-hbm" aria-controls="tab-hbm"
            aria-selected="false" tabindex="-1" data-tab="hbm">HBM Topology<small>memory stacks</small></button>
    <button class="tab" role="tab" id="tabbtn-syslog" aria-controls="tab-syslog"
            aria-selected="false" tabindex="-1" data-tab="syslog">System log<small>errors · warnings · messages</small></button>
  </nav>
  <main class="content">
  <div id="newStatusStrip">
    <div class="card"><div class="k">Card</div><div class="v" id="nsCard">—</div><div class="s" id="nsCardSub">—</div></div>
    <div class="card"><div class="k">Chip</div><div class="v" id="nsChip">—</div><div class="s">GA100 die</div></div>
    <div class="card"><div class="k">Driver</div><div class="v" id="nsDriver">—</div><div class="s">card access state</div></div>
  </div>
  <section id="tab-guide" role="region" aria-label="Guided unlock">
    <div class="card">
      <h2 id="guide-head" tabindex="-1" style="margin-top:0">Guided unlock</h2>
      <div class="note">Eight steps, one action each. Nothing burns until you type the word BURN.</div>
      <!-- task 52: post-first-burn availability — the row stays hidden
           until the burn journal has >=1 entry (guideTick reveals it);
           the save-forever report works from that moment on -->
      <div class="mbtnrow" id="g-frrow" style="display:none;justify-content:flex-start;margin-top:6px">
        <button class="btn go" type="button" data-gact="fullreport">Save full report (keep this file forever)</button>
        <span class="note">if anything ever needs diagnosing, this one file tells the whole story — nothing else is needed</span>
      </div>
    </div>
    <!-- P2 status strip (§2.5): #livebar and the real burn-window pill
         (#bq-window, kept live by the existing pollWindow) are RE-PARENTED
         into this container in Simple mode (appendChild of the real nodes —
         no duplicated ids) and restored to the siderail / Glitch tab in
         Advanced mode; #gstrip2 is the guide-owned one-line interpretation
         feed. -->
    <div id="gstrip"><div class="card" id="gstrip2"><span class="note" id="ginterp">awaiting first poll…</span></div></div>
    <!-- 227d F24: build diagnostics line — the dev-build drift sentence
         lives here (visible but plainly diagnostics) while the buyer-
         facing top bar keeps only the neutral version chip. Filled by
         updCheck only in the dev_ahead state; hidden otherwise. -->
    <div class="note" id="gdiag-build" style="display:none;margin-top:6px"></div>
    <div class="card" id="g-update" style="display:none;margin:10px 0" aria-live="polite"></div>
    <div class="card" id="g-window" style="display:none;margin:10px 0" aria-live="polite"></div>
    <div id="gsteps"></div>
  </section>
  <section id="tab-explorer" class="tabpane on" role="tabpanel" aria-labelledby="tabbtn-explorer">
  <div class="card verdict" id="cardless" style="display:none"></div>
  <div class="card verdict warnv" id="dumpsrc" style="display:none"></div>
  <div class="card verdict warnv" id="nodata" style="display:none"></div>
  <div id="dumpwrap">
  <div class="card"><div class="bhead"><div><div class="bname">Fuse Explorer</div><div class="note" id="x-sub">Which parts of the chip are on, off or defective</div></div>
    <div class="bacts" id="statebtns" role="group" aria-label="State to show"></div></div></div>
  <div class="card verdict" id="verdict"></div>
  <div class="tiles" id="x-tiles" style="display:none"></div>

  <div class="card"><h3>Chip parts</h3>
    <div class="legend">
      <span><i class="sw on"></i>on</span>
      <span><i class="sw off"></i>off, healthy</span>
      <span><i class="sw dead"></i>defective, off</span>
      <span><i class="sw deadon"></i>defective, but switched on</span>
    </div>
    <div id="topo"></div></div>

  <div class="card"><h3>Compute units</h3>
    <div class="legend">
      <span><i class="sw on"></i>on</span>
      <span><i class="sw off"></i>off, healthy. Can be unlocked</span>
      <span><i class="sw dead"></i>defective. Can never be used</span>
      <span>Each box is 2 SM. Click a box for its registers.</span>
    </div>
    <div id="tpcmap"></div></div>

  <div class="card"><h3>Fuse status</h3><div class="stline" id="status"></div></div>

  <div class="card"><h3>Feature inventory</h3>
    <div class="actrow"><div class="note">Reads every fuse and lists each feature that can be unlocked. Nothing is changed. Unload the NVIDIA driver first. <span id="invmeta"></span></div>
      <div class="mbtnrow"><button class="btn" type="button" id="invbtn">Refresh inventory</button></div></div>
    <div id="invwrap" style="margin-top:10px"></div></div>
  </div><!-- /#dumpwrap: dimmed + labelled when the shown dump is not the present card -->

  <div class="card"><h3>Shadow registers</h3><div class="note">The values the chip loaded from its fuses at startup.</div>
    <div class="scroll" id="shadow"></div></div>

  <div class="card"><h3>Fuse rows (0–511)</h3>
    <div class="flexline" style="margin:0"><span class="flexline" id="rowbtns" style="margin:0"></span>
      <input type="text" id="search" placeholder="search row # or hex value…" aria-label="Search the fuse rows">
      <span class="note" id="rowcount"></span></div>
    <div class="scroll" id="rowtable" tabindex="0" role="region"
         aria-label="fuse rows — arrow keys move the active row, Enter selects"></div>
    <div id="detail"></div></div>

  <div class="card"><h3>Interpretation log</h3><div id="interp" class="note"></div></div>

  <details><summary>Kernel messages from the card's startup</summary><pre id="dmesg"></pre></details>
  <details><summary>Raw fuse registers, 0x820000 to 0x824400, without zeros</summary>
    <input type="text" id="hexsearch" placeholder="filter offset/value…" style="margin-top:6px">
    <div class="scroll" id="hextable" style="margin-top:6px"></div></details>

  </section>

  <section id="tab-glitch" class="tabpane" role="tabpanel" aria-labelledby="tabbtn-glitch">
    <div class="card"><div class="note">Glitch &amp; Burn controls are available when this
    page is served by the live console (<span class="mono">ga100vfi.console</span>).</div></div>
  </section>
  <section id="tab-drivers" class="tabpane" role="tabpanel" aria-labelledby="tabbtn-drivers">
    <div class="card"><div class="note">Driver management is available in live mode.</div></div>
  </section>
  <section id="tab-gpu" class="tabpane" role="tabpanel" aria-labelledby="tabbtn-gpu">
    <div class="card"><div class="note">GPU info is available in live mode.</div></div>
  </section>
  <section id="tab-oc" class="tabpane" role="tabpanel" aria-labelledby="tabbtn-oc">
    <div class="card"><div class="note">Overclocking is available in live mode.</div></div>
  </section>
  <section id="tab-bench" class="tabpane" role="tabpanel" aria-labelledby="tabbtn-bench">
    <div class="card"><div class="note">The benchmark is available in live mode.</div></div>
  </section>
  <section id="tab-stress" class="tabpane" role="tabpanel" aria-labelledby="tabbtn-stress">
    <div class="card"><div class="note">Stress tests are available in live mode.</div></div>
  </section>
  <section id="tab-hbm" class="tabpane" role="tabpanel" aria-labelledby="tabbtn-hbm">
    <div class="card"><div class="note">HBM topology is available in live mode.</div></div>
  </section>
  <section id="tab-syslog" class="tabpane" role="tabpanel" aria-labelledby="tabbtn-syslog">
    <div class="card"><div class="note">The system log is available in live mode.</div></div>
  </section>
  </main>
  <aside class="siderail" id="siderail">__LIVEBAR__</aside>
  </div>

  <div id="auditbg" role="dialog" aria-modal="true" aria-label="unit audit"><div id="audit"></div></div>
  <div id="modebg" role="dialog" aria-modal="true" aria-label="choose console mode">
    <div class="card" id="modechooser">
      <div class="modehead">How do you want to drive the fuse console?</div>
      <div class="modesub">You can switch any time with the Simple | Advanced control in the top bar — this question appears once.</div>
      <div id="modecards">
        <button class="modecard" id="modechoice-simple" type="button">
          <div class="modetitle">Guided <span class="modetag">recommended</span></div>
          <div class="modedesc">I want to unlock my card and I don't need to read registers. Walk me through it step by step.</div>
        </button>
        <button class="modecard" id="modechoice-advanced" type="button">
          <div class="modetitle">Expert console</div>
          <div class="modedesc">I know the fuse workflow; give me the full console.</div>
        </button>
      </div>
      <div id="modesafe">Nothing burns until you type the word BURN</div>
    </div>
  </div>
  <!-- P2 glossary overlay (§5): same dialog pattern as #modebg/#dpbg.
       Core entries land here; P4 adds the remaining terms (Goldilocks
       window, PLM unlock, cold cycle, unlock receipt, FF record, poisoned). -->
  <div id="glossary" role="dialog" aria-modal="true" aria-label="plain-language glossary">
    <div class="card" id="glossarycard">
      <div class="flexline" style="justify-content:space-between; align-items:center">
        <b>Plain-language glossary</b>
        <button class="btn" id="glossary-close" type="button">Close</button>
      </div>
      <div class="glentry" id="gl-sm"><b>SM (streaming multiprocessor)</b>
        <div class="gldef">One of the card's blocks of compute cores; more enabled
          SMs = more work the card can do at once (2 SMs per TPC, 8 TPC per GPC).</div></div>
      <div class="glentry" id="gl-defective"><b>DEFECTIVE</b>
        <div class="gldef">Silicon that is physically broken, read from the permanent
          FF defect words; a defective part can never be enabled, and the count
          never changes.</div></div>
      <div class="glentry" id="gl-headroom"><b>Headroom</b>
        <div class="gldef">Parts that are healthy today but switched off at the
          factory (including whole powered-down GPCs); exactly what the unlock can
          win back.</div></div>
      <div class="glentry" id="gl-driver"><b>Driver bound / unbound</b>
        <div class="gldef">Whether the graphics driver has taken control of the
          card; while it has, the console must not poke the card directly, so
          unlock steps pause.</div></div>
      <div class="note" style="margin-top:10px">More terms join with the later steps.</div>
    </div>
  </div>
  <!-- P50 'more detail' info sheet: the four guide links to Advanced views
       open THIS read-only overlay instead of flipping the mode (task 50:
       Simple mode never auto-switches — the footer opt-in is the user's
       own hand). Same dialog pattern as #glossary; title/body/act filled
       per link at open time, nothing persisted. -->
  <div id="dsheet" role="dialog" aria-modal="true" aria-label="what this advanced view shows">
    <div class="card" id="dsheetcard">
      <div class="flexline" style="justify-content:space-between; align-items:center">
        <b id="dsheet-title"></b>
        <button class="btn" id="dsheet-close" type="button">Close</button>
      </div>
      <div id="dsheet-body"></div>
      <div id="dsheet-foot">
        <button class="btn" id="dsheet-open" type="button">Open Advanced mode</button>
      </div>
    </div>
  </div>
  <!-- P3 guide: the typed-BURN gate (spec §3 Step 5). Simple mode shows
       the confirmation demanding the exact phrase the server checks
       (phrase must be "BURN", case-insensitive) BEFORE the existing
       Arm & burn machinery fires — a wrapper, never a replacement: the
       real flow and every server gate run unchanged behind it. -->
  <div id="burngate" role="dialog" aria-modal="true" aria-label="typed burn confirmation">
    <div class="card" id="burngatecard">
      <!-- 227b F10 (owner complaint 2026-12-16): the confirmation must LEAD
           with the plain consequence — what permanently changes, how many
           words/rows, which pass. openBurnGate() rewrites #bg-summary with
           the live queue census; internal planner notes live in title=
           tooltips, never as the body of a consent dialog. -->
      <!-- 227d2: the R41/R42 law line restored VERBATIM above the F10 census
           (p70 GATE150 reads the CLOSED modal — this static line is what the
           perm check sees; the census below is rewritten live on open). -->
      <b>This is permanent. There is no undo.</b>
      <b id="bg-summary">This permanently rewrites the queued fuse records on this card. There is no undo.</b>
      <div class="note" style="margin-top:6px">Type BURN to prove you mean it — every burn is
        checked after it completes, and the first failed safety check halts the whole set of burns.
        These writes are one-time and final — a wrong burn can permanently damage the card;
        no responsibility is accepted by the developer.</div>
      <!-- task 51: scarce-tier waste-prevention ack. Deliberate friction
           ONLY when the plan leaves barely any slots; the HARD refusal
           remains the server's budget guard (FR-1 honesty). Rebuilt
           unchecked on every gate open — never persisted anywhere. -->
      <div id="bg-scarce" style="display:none">
        <label class="gcheck" for="bg-ack"><input type="checkbox" id="bg-ack">
          <span id="bg-acktext"></span></label>
      </div>
      <!-- task 114b F5 (111 fix #4): block 27 (and any future disputed
           word) never burns on silently-recommended copy — while the
           compiled plan queues one, the typed-BURN input stays inert
           until this exact acknowledgement lands. Rebuilt unchecked on
           every gate open, same lifecycle as the scarce ack. -->
      <div id="bg-disputed" style="display:none">
        <label class="gcheck" for="bg-ackd"><input type="checkbox" id="bg-ackd">
          <span id="bg-ackdtext"></span></label>
      </div>
      <input type="text" id="bg-phrase" autocomplete="off" spellcheck="false"
             placeholder="Type BURN here" aria-label="type the word BURN">
      <div class="mbtnrow" style="margin-top:10px">
        <button class="btn danger" id="bg-fire" type="button">Arm &amp; burn</button>
        <button class="btn" id="bg-cancel" type="button">Cancel — nothing armed</button>
      </div>
      <div class="bad" id="bg-hint" style="margin-top:6px;display:none">That is not the word. Type BURN.</div>
    </div>
  </div>
  <div id="dpbg" role="dialog" aria-modal="true" aria-label="saved dumps">
    <div class="card" id="dumppicker">
      <div class="flexline" style="justify-content:space-between; align-items:center">
        <b>Saved dumps — newest first</b>
        <span class="flexline">
        <button class="btn" id="dumppicker-dedupe"
          title="Find saved dumps whose FUSE CONTENT is identical to another dump of the same card (timestamps/dmesg/lspci ignored). Each identical group keeps its oldest dump; anything different — one differing row, another card — is kept. Dry-run first, delete on confirm.">Dedupe</button>
        <button class="btn" id="dumppicker-close">Close ✕</button>
        </span>
      </div>
      <div class="card verdict" id="dedupebox" style="display:none;margin-top:8px"></div>
      <div class="scroll" id="dumplist" style="margin-top:8px"></div>
    </div>
  </div>

  <footer>
    <span>data: ga100vfi.fusedump + ga100vfi.console</span>
    <span>FF decode: chain=bits[4:0] iff=bit5 block=bits[15:6] data=bits[31:16]</span>
    <span>Burns need a one-time permission, values that only ever flip 0→1, and an open safe window — the console flips the low-level switches itself and otherwise leaves the data register alone</span>
  </footer>
</div>

<script id="dumpdata" type="application/json">__PAYLOAD__</script>
<script id="ffcatdata" type="application/json">__FFCAT__</script>
<script>
"use strict";
let D = JSON.parse(document.getElementById("dumpdata").textContent);
// task 221b (unification phase 2): the __ADVANCED__ recipe embed is GONE —
// the master burn plan renders from GET /api/master_plan (task 221a's
// single server-side burn registry), so every registry feature appears in
// the plan by construction and the page adds no client-side plan math.
// task 41: chain-1 FF field catalog [name, global_bit_start, width],
// embedded from service.FF_FIELDS — the SAME catalog the server's plane
// gate uses. Global bit g lives in block g//16, data bit g%16.
const FF_CAT = JSON.parse(document.getElementById("ffcatdata").textContent);
// Same overlap arithmetic as service.ff_fields_for (data window of a block).
function ffFieldsFor(block) {
  const lo = block * 16, out = [];
  for (const [name, g, w] of FF_CAT) {
    const a = Math.max(g, lo), b = Math.min(g + w, lo + 16);
    if (a < b) out.push({name, g, w, dlo: a - lo, n: b - a, fbit0: a - g});
  }
  return out;
}
// Shadow key holding a field's dead-silicon readout (dump.json shadow
// names; mirrors FF_FIELD_DEFECT's register set, service.py).
function defectKey(name) {
  return name.startsWith("TPC_GPC")
    ? "TPC_DEFECTIVE_" + name.split("_")[1]
    : name.replace("_DISABLE", "_DEFECTIVE");
}
// task 35c: the burn queue is declared HERE (page script, var → global) so
// the proposed-burns panel can read it during first paint, before the
// live-boot script loads; the live-boot script uses this same binding.
var burnQueue = [];
// the queue is the owner's prepared work — a page refresh must not wipe it
// (Goldilocks survives the reload, so the queue must too). Restored here,
// before first paint; persisted on every renderQueue().
try {
  const _q = JSON.parse(localStorage.getItem("ga100.burnQueue") || "[]");
  if (Array.isArray(_q)) burnQueue = _q.filter(
    q => q && (typeof q.word === "string" || typeof q.word === "number"));
} catch (e) {}
// pristine copy of the server seed (the current card's own dump, or the
// empty STUB) — "Back to current" restores the default face from it.
const SEED = JSON.parse(document.getElementById("dumpdata").textContent);
// Stock baseline of the PRESENT card (task 24): the first dump ever saved
// for its serial (dumps/sn-<serial>/stock.json via /api/stock). null = no
// baseline yet — the stock view then shows the now state and says so.
let STOCK = null;
let STOCK_NOTE = "";

const fmt = v => "0x" + ((v ?? 0) >>> 0).toString(16).toUpperCase().padStart(8, "0");
const bitsOf = v => { const b = []; v = (v ?? 0) >>> 0;
  for (let i = 0; i < 32; i++) if ((v >>> i) & 1) b.push(i); return b; };
const pop = v => bitsOf(v).length;
const esc = s => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;")
  .replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#39;");
// 178 item 10 / 184 item 4: predicted-vs-actual restored — deleted in
// a17b6cd ("single burn trigger") as undocumented collateral against
// docs/CONSOLE.md "burn report": VERIFY OK adds after_state + the
// Predicted vs Actual table when a matching preview was run. Compact per
// owner: row | predicted after | predicted last-wins | actual readback |
// actual last-wins. lastPreview is captured by the read-only preview
// handler (LIVEBOOT) and persisted server-side as last-preview.json
// (GET /api/burn/last). Verbatim restore of the a17b6cd^ block.
let lastPreview = null;
// predicted-vs-actual: preview after-word + collision verdict against
// the post-burn readback + post-burn last-wins scan; mismatch red.
function pvaRowHtml(name, predAfter, predWin, as) {
  if (!as) return "";
  const okRb = as.readback === predAfter, okWin = predWin === as.last_wins;
  return `<tr><td>${esc(name)}</td>` +
    `<td class="mono">${fmt(predAfter)}</td><td>${esc(predWin || "—")}</td>` +
    `<td class="mono ${okRb ? "ok" : "bad"}">${fmt(as.readback)} ${okRb ? "✓" : "✗ MISMATCH"}</td>` +
    `<td class="${okWin ? "ok" : "bad"}">${esc(as.last_wins)}${okWin ? " ✓" : " ✗ MISMATCH"}</td></tr>`;
}
function predictedVsActualHtml(j) {
  if (!lastPreview || !j || !j.after_state) return "";
  if (lastPreview.row !== j.row || lastPreview.value !== j.value) return "";
  const pv = lastPreview.value >>> 0, pw = (lastPreview.collisions || {}).last_wins;
  return `<div style="margin-top:8px"><b>Predicted vs Actual</b>` +
    `<table><tr><th></th><th>predicted after</th><th>predicted last-wins</th>` +
    `<th>actual readback</th><th>actual last-wins</th></tr>` +
    pvaRowHtml("row " + j.row, pv, pw, j.after_state) +
    (j.mirror ? pvaRowHtml("mirror row " + j.mirror.row, pv, pw, j.mirror.after_state) : "") +
    `</table></div>`;
}
// verified FF-record field map: chain=bits[4:0], iff=bit5, block=bits[15:6], data=bits[31:16]
const ffDecode = v => ({ ch: v & 0x1F, iff: (v >> 5) & 1,
                         blk: (v >> 6) & 0x3FF, data: (v >>> 16) & 0xFFFF });
// rev-121b P2: the per-record `feature` label lists EVERY selected
// feature that actually moves a bit on the word (joined with ' + ', the
// ONE basis the combined burn list uses too) — every view of a word
// therefore shows the same moving-features set. Membership, never
// equality, is how a feature list is queried client-side.
const featHas = (label, name) =>
  String(label || "").split(" + ").indexOf(name) !== -1;

// ---- task 32: last-wins-aware "already present" (single source) ----
// The controller replays FF records in row order and the LAST record per
// (chain, block) wins at boot (ga100_ff.decode, rev-123 B3), so a
// word is already EFFECTIVE only when the last live record of its OWN
// (chain, block) equals it. A matching word that a later record of the
// same (chain, block) overrides is NOT effective — it needs re-burn.
// (Rows outside the FF region 222-487 are direct OTP words, never block
// records; blank = 0x0/0xFFFFFFFF, same rule as the row table and the
// server's ff_layout_from_rows.) Returns
//   {state:"present", row}                       — last record of the record IS this word
//   {state:"superseded", row, byRow}             — this word is in the (chain,block), a later record wins
//   null                                         — word not in the (chain,block)
function lastWinsStatus(word) {
  const rows = D.rows || {};
  const f = ffDecode(word);
  if (f.iff) return null;   // IFF macro words have no block replay to win
  let lastRow = -1, lastVal = null, foundRow = null;
  const de = ffDecEnd();
  for (const k of Object.keys(rows)) {
    const r = +k, v = rows[k];
    if (typeof v !== "number" || v === 0 || v === 0xFFFFFFFF) continue;
    // Only rows INSIDE the decoder window are replayed records; words
    // above the boundary are IFF instructions (never last-wins contenders).
    if (r < 222 || r > de) continue;
    const g = ffDecode(v);
    // (chain, block), not block alone: a chain-2 record of the same block
    // number does NOT replay over this chain's word (rev-123 B3).
    if (g.iff || g.blk !== f.blk || g.ch !== f.ch) continue;
    if (r > lastRow) { lastRow = r; lastVal = v; }
    if (v === word && foundRow === null) foundRow = r;
  }
  if (lastVal === word) return { state: "present", row: lastRow };
  if (foundRow !== null) return { state: "superseded", row: foundRow, byRow: lastRow };
  return null;
}
// DIRECT OTP rows (<222, plain words — advanced manual steps): the effect
// is achieved when every delta bit is already set in the dump's row value.
function directStepPresent(step) {
  const rows = D.rows || {};
  return step.rows.every(r => {
    const v = rows[String(r)];
    return typeof v === "number" && ((v >>> 0) & step.delta) === step.delta;
  });
}

// FF decoder boundary from the card's OWN dump (rev-105, …075 brick
// 2026-11-28): the first burned row with bit5 set is the IFF terminator —
// IFF_RECORD.start points there; the FF decoder consumes rows BELOW it
// and rows from it up execute as pre-firmware IFF INSTRUCTIONS (burning
// a record there arms an instruction: DEVID at 313/314 bricked …075 —
// the card stopped enumerating). The server computes ff_dec_end into
// every ff_layout (live scan and embedded in saved dumps); 487 is the
// stock boundary used only when no dump is loaded.
function ffDecEnd() {
  const L = (typeof D !== "undefined" && D && D.ff_layout) || null;
  return (L && typeof L.ff_dec_end === "number") ? L.ff_dec_end : 487;
}
const REGIONS = [
  { min: 0,  max: 47,  name: "MAIN", desc: "main array — paired option words (row 0 = 0x53557C3D known-good signature, bit 5 = DISABLE_SW_OVERRIDE)" },
  { min: 48, max: 95,  name: "UNIQ", desc: "main array — unpaired rows (hash / per-chip data)" },
  { min: 96, max: 221, name: "FPF",  desc: "FPF region — production-writable config rows (96–221)" },
  { min: 222, max: 487, name: "FF",  desc: "fuseless-fuse region — boot-replayed records (222–487), last record per block wins" },
];
const regionOf = r => {
  const de = ffDecEnd();
  if (r >= 222 && r <= 487 && r > de)
    return { min: de + 1, max: 487, name: "IFF",
      desc: `IFF boot-stream instructions (this card's decoder boundary is row ${de}; rows above run at boot before the firmware — burning one ARMS it; the …075 brick)` };
  if (r >= 222 && r <= 487 && de < 487)
    return { min: 222, max: de, name: "FF",
      desc: `fuseless-fuse records (222–${de} on this card), last record per block wins` };
  return REGIONS.find(x => r >= x.min && r <= x.max) ||
    { min: 488, max: 511, name: "START", desc: "startup instructions — the card runs them at every start. P2P is burned here." };
};

// ---------------------------------------------------------------- renderers
// Data-source state for the dump-derived panels: null = the shown dump
// belongs to the card in the slot (or nothing to compare against);
// {reason:"absent"|"different", curSerial} = the shown dump is SAVED data
// of another card — label it, don't render it as present-tense live.
let STALE = null;
function staleSuffix() {
  if (!STALE) return "";
  return STALE.reason === "absent" ? "  —  card not present"
    : STALE.reason === "history" ? "  —  browsing saved dump"
    : "  —  different card present (serial " + (STALE.curSerial || "unknown") + ")";
}
function renderMeta() {
  const nb = Object.entries(allRows()).filter(([r, v]) => !isBlank(+r, v)).length;
  const sn = D.serial ? "serial " + D.serial
    : "no serial" + (D.serial_source === "unavailable" ? " (unreadable)" : "");
  const rev = String(D.revision || "").replace(/^0x/i, "").toUpperCase();
  const drv = (D.driver && D.driver !== "none" && D.driver !== "null")
    ? "driver " + D.driver : "no driver attached";
  uiText(document.getElementById("meta"),
    (STALE ? "SAVED DUMP OF  " : "") +
    `Card ${D.bdf}  ·  ${sn}  ·  chip ${D.vendor}:${D.device} rev ${rev}  ·  ${drv}  ·  ` +
    `read ${D.started}  ·  card ID stamp ${D.fingerprint}  ·  ${Object.keys(allRows()).length} fuse rows, ${nb} of them hold data` +
    staleSuffix());
}

function renderStatus() {
  const status = D.status || {};
  const cards = [], notes = [];
  // One line: name and value. The meaning is shown beside it only when
  // something needs attention; the rest is under "What these mean".
  const add = (k, v, cls, note) => {
    const flag = cls === "warn" || cls === "bad" || v === "—";
    cards.push(`<span class="sti" data-key="status.${k}" title="${esc(note || "")}"><span class="stk">${k}</span> ` +
      `<b class="mono ${cls}">${v}</b>${flag && note ? ` <span class="${cls || "stk"}">${esc(note)}</span>` : ""}</span>`);
    if (note) notes.push(`<div><b>${k}</b> ${esc(note)}</div>`);
  };
  // Unknown (null) registers must never render as a definitive state (B3).
  const NODATA = "no data — probe failed/paused";
  add("CRC_STATUS", status.CRC_STATUS == null ? "—" : fmt(status.CRC_STATUS),
    status.CRC_STATUS == null ? "" : (status.CRC_STATUS === 0x55 ? "ok" : "bad"),
    status.CRC_STATUS == null ? NODATA
      : status.CRC_STATUS === 0x55 ? "fuse block parses cleanly" : "hash regions invalid");
  add("DSOV", status.DSOV == null ? "—" : String(status.DSOV & 1),
    status.DSOV == null ? "" : (status.DSOV & 1) ? "" : "warn",
    status.DSOV == null ? NODATA
      : (status.DSOV & 1) ? "factory-locked (normal)" : "glitch/burn gate OPEN");
  add("SBFE", status.SBFE == null ? "—" : String(status.SBFE & 1), "",
    status.SBFE == null ? NODATA
      : (status.SBFE & 1) ? "writes confined to FPF 96–221" : "arbitrary FF writes allowed");
  add("EFP", status.EFP == null ? "—" : String(status.EFP & 1), "",
    status.EFP == null ? NODATA : "fuse programming enable bit");
  add("EN_SW_OVERRIDE", status.EN_SW_OVERRIDE == null ? "—" : fmt(status.EN_SW_OVERRIDE),
    "", status.EN_SW_OVERRIDE == null ? NODATA : "row-read override state");
  add("PRIV_MASK", status.PRIV_MASK == null ? "—" : fmt(status.PRIV_MASK),
    status.PRIV_MASK == null ? "" : (status.PRIV_MASK === 0xFFFFFFFF ? "ok" : "warn"),
    status.PRIV_MASK == null ? NODATA : "PLM state");
  const p2p = (D.p2p_rows || {}).state;
  add("P2P fuses", p2p === "burned" ? "burned" : p2p === "factory" ? "not burned" : p2p ? "unknown value" : "—",
    p2p === "burned" ? "ok" : p2p === "other" ? "warn" : "",
    p2p === "burned" ? "takes effect after a full power-off; also needs two cards and a driver that supports P2P"
      : p2p === "factory" ? "factory setting" : p2p ? "neither the factory nor the P2P value"
      : "not in this scan. Unload the NVIDIA driver and press Run full dump");
  const smi = (D.nvidia_smi || "").trim();
  // Short verdict in the tile, full nvidia-smi text on hover: the raw error
  // sentence stretched the whole status row.
  // the first line of the query is its column heading, not a card
  const rows = smi.split("\n").map(x => x.trim()).filter(x => x && !/^name,/i.test(x));
  const smiLine = (rows[0] || "").replace(/^NVIDIA /, "") + (rows.length > 1 ? ` (+${rows.length - 1} more)` : "");
  const smiText = /couldn't communicate with the NVIDIA driver/i.test(smi) ? "not running"
    : /No devices/i.test(smi) ? "no card found"
    : smiLine.length > 48 ? smiLine.slice(0, 47) + "…" : smiLine;
  const smiBad = /couldn't communicate|No devices|error|ERR|failed/i.test(smi);
  add("Driver", smiText ? esc(smiText) : "not queried", smiText ? (smiBad ? "bad" : "ok") : "",
    smiBad ? "the NVIDIA driver cannot use the card" : "what the NVIDIA driver reports");
  uiPaint("status", document.getElementById("status"), cards.join("") +
    `<details class="sth"${(document.querySelector("#status details") || {}).open ? " open" : ""}><summary>What these mean</summary><div>${notes.join("")}</div></details>`);
}

function renderVerdict() {
  const el = document.getElementById("verdict");
  const gpc = D.shadow ? D.shadow.GPC_DISABLE : undefined;
  const fbp = D.shadow ? D.shadow.FBP_DISABLE : undefined;
  if (gpc == null || fbp == null) {
    el.classList.toggle("good", false);
    uiPaint("verdict", el, "waiting for data…");
    return;
  }
  const zeroed = gpc === 0 && fbp === 0;
  const wrongOn = ((D.shadow.GPC_DEFECTIVE ?? 0) & ~gpc) || ((D.shadow.FBP_DEFECTIVE ?? 0) & ~fbp);
  const html = zeroed || wrongOn
    ? `<b class="bad">${wrongOn ? "A defective part is switched on." : "Every part is switched on, including any defective ones."}</b><br>
       If you burned GPC/FBP records: a bit-exact row readback does NOT mean the mask
       followed (verified twice on (1,19) FBP and (1,8) GPC). Check
       <span class="mono">STATUS_OPT_*</span>: if the chain didn't latch, the card
       boots trying to use dead units (GFW stalls at progress 0x1) and needs a
       corrective burn or is parked.`
    : `<b class="ok">No defective part is switched on.</b>`;
  el.classList.toggle("good", !zeroed && !wrongOn);
  uiPaint("verdict", el, html);
}

// topology ---------------------------------------------------------------
let curState = "now";
const STATES = { stock: ["Stock state", "The card as it left the factory"],
                intended: ["Intended", "The card with every healthy part switched on"],
                now: ["NOW (live)", "The card as it is now"] };
// Key figures, filled by renderTopo and renderTpc so they always match the maps.
const XT = {mem: null, sm: null};
function xTiles() {
  const el = document.getElementById("x-tiles"), m = XT.mem, t = XT.sm;
  if (!el) return;
  uiDisp(el, m && t ? "" : "none");
  if (!m || !t) return;
  const tile = (n, v, note, cls) => `<div class="card"><h3>${n}</h3><div class="bbig ${cls || ""}">${v}</div><div class="bcap"><span>${note}</span></div></div>`;
  const left = t.sm_max - t.sm_now;
  uiPaint("x-tiles", el, tile({stock: "SM in stock state", intended: "SM intended", now: "SM now"}[curState], `${t.sm_now} <small>of 128</small>`, "compute units on") +
    tile("SM after unlock", t.sm_max, left > 0 ? `${left} more can be unlocked` : "nothing left to unlock", "ok") +
    (curState !== "now" ? tile("Memory partitions", `${m.on} <small>of 12</small>`, "partitions on")
      : tile("Memory", m.gb === null ? "—" : `${m.gb} <small>GB</small>`, m.gb === null ? `<span title="${esc(m.tip)}">${m.why}</span>` : `${m.on} of 12 memory partitions on`)) +
    tile("Defective", `${t.sm_def} <small>SM</small>`, "can never be used", t.sm_def ? "bad" : ""));
  uiText(document.getElementById("x-sub"), STATES[curState][1]);
}
function renderStateBtns() {
  const sb = document.getElementById("statebtns");
  sb.innerHTML = Object.entries(STATES).map(([k, [l, tip]]) =>
    `<button class="btn ${k === curState ? "on" : ""}" type="button" aria-pressed="${k === curState}" title="${tip}" data-st="${k}">${l}</button>`).join("");
  sb.querySelectorAll("button").forEach(b => b.onclick = () => {
    curState = b.dataset.st;
    sb.querySelectorAll("button").forEach(x => { x.classList.toggle("on", x === b); x.setAttribute("aria-pressed", String(x === b)); });
    renderTopo();
    renderTpc();
    renderProposedBurns();
  });
}
function unit(cls, name, sub, audit) {
  return `<div class="unit ${cls}" data-audit="${audit}" ` +
    `title="click for full register audit">${name ? `<b>${name}</b>` : ""}<span>${sub}</span></div>`;
}
function renderTopo() {
  const sh = D.shadow || {};
  const gpcDef = sh.GPC_DEFECTIVE ?? 0, fbpDef = sh.FBP_DEFECTIVE ?? 0;
  let gpcDis, fbpDis;
  if (curState === "stock") {
    // Stock = THIS card's own first-saved dump (stock.json), same
    // extraction as NOW. No baseline yet -> show the now state; the
    // note below says it is the first record.
    const ss = (STOCK && STOCK.shadow) || sh;
    gpcDis = ss.GPC_DISABLE ?? 0; fbpDis = ss.FBP_DISABLE ?? 0;
  } else if (curState === "intended") {
    // Per-card, derived from THIS card's dump: the unlock goal is to
    // re-enable every unit that is not defective, so the intended
    // disable mask equals the card's own defective mask.
    gpcDis = gpcDef; fbpDis = fbpDef;
  } else { gpcDis = sh.GPC_DISABLE ?? 0; fbpDis = sh.FBP_DISABLE ?? 0; }
  let gpcHtml = "", fbpHtml = "";
  for (let i = 0; i < 8; i++) {
    const dead = (gpcDef >> i) & 1, dis = (gpcDis >> i) & 1;
    const cls = dead ? (dis ? "dead" : "deadon") : (dis ? "off" : "u-on");
    const sub = dead ? (dis ? "defective" : "ON!") : (dis ? "off" : "on");
    gpcHtml += unit(cls, "GPC" + i, sub, "gpc:" + i);
  }
  for (let i = 0; i < 12; i++) {
    const dead = (fbpDef >> i) & 1, dis = (fbpDis >> i) & 1;
    const cls = dead ? (dis ? "dead" : "deadon") : (dis ? "off" : "u-on");
    const sub = dead ? (dis ? "defective" : "ON!") : (dis ? "off" : "on");
    fbpHtml += unit(cls, "FBP" + i, sub, "fbp:" + i);
  }
  const liveG = 8 - pop(gpcDis), liveF = 12 - pop(fbpDis);
  // rev-123 B1: GB only from the card's OWN HBM strap identity —
  // the old liveF * 8 multiplied by the A100-80GB per-FBP default and
  // shipped 64/80 GB on an 8 GB CMP 170HX. No identity -> the pill says
  // so; it never prints an invented GB figure (nulls render as the
  // honest note, never as 0).
  const cap = (D && D.ceilings) || {};
  const perG = typeof cap.per_fbp_gb === "number" ? cap.per_fbp_gb : null;
  XT.mem = {on: liveF, gb: perG === null || curState !== "now" ? null : liveF * perG, why: "not included in this scan", tip: cap.mem_note || ""};
  const wrong = (gpcDef & ~gpcDis) || (fbpDef & ~fbpDis);
  uiPaint("topo", document.getElementById("topo"),
    `<div class="units">${gpcHtml}</div><div class="units">${fbpHtml}</div>` +
    (wrong ? `<div class="bad" style="margin-top:10px">Boxes marked <b>ON!</b> are defective but switched on. The card can hang at startup.</div>` : "") +
    `<div class="note" style="margin-top:12px">GPC are the compute groups: ${liveG} of 8 on, ${8 - pop(gpcDef)} usable. FBP are the memory partitions: ${liveF} of 12 on, ${12 - pop(fbpDef)} usable.` +
    (perG === null || curState !== "now" ? "" : ` Memory size from: ${esc(cap.mem_basis || "HBM strap decoded")}.`) + `</div>`);
  xTiles();
}

// TPC map -----------------------------------------------------------------
const TPC_FFDEF = [0x8205c8,0x820508,0x82050c,0x820514,0x820564,0x8205ac,0x820b84,0x820b80];
function computeTpc(dump) {
  // Mirror of fusedump.tpc_summary(). DEFECTIVE = FF-region words
  // (TPC_FFDEF, kate-land ga100-options offsets) — readable and correct
  // even for floorswept GPCs; the hex window, when present, is ground
  // truth and repairs old dumps whose shadow keys came from the runtime
  // word. 0x820760 (SKU) and 0x820C38 (runtime) both read 0xFF on a
  // power-gated GPC — power artifact, never a defect count.
  // `dump` defaults to the shown dump; the stock view passes STOCK so
  // the very same extraction runs over the card's own baseline.
  const D0 = dump || D;
  const sh = D0.shadow || {};
  const hw = D0.hexnonzero || [];
  const word = off => { const e = hw.find(([o]) => o === off); return e ? e[1] >>> 0 : null; };
  const gpcDef = sh.GPC_DEFECTIVE ?? 0, gpcDis = sh.GPC_DISABLE ?? 0;
  const gpcs = [], totals = { sm_now: 0, sm_max: 0, sm_defective: 0,
                              sm_recoverable: 0, tpc_defective: 0,
                              tpc_recoverable: 0, have_data: false };
  const pop = v => { let n = 0; while (v) { n += v & 1; v >>>= 1; } return n; };
  for (let g = 0; g < 8; g++) {
    // FF word: authoritative; window present means a covered offset that
    // is absent reads ZERO (do not fall through to the poisoned shadow key)
    let def = hw.length ? (word(TPC_FFDEF[g]) ?? 0)
                        : (sh["TPC_DEFECTIVE_GPC" + g] ?? sh["TPC_DISABLE_" + g]);
    let dis = sh["TPC_DISABLE_GPC" + g];
    if (dis == null) dis = word(0x820c38 + 4 * g);
    if (def == null && dis == null) { gpcs.push({ gpc: g, available: false }); continue; }
    def = ((def ?? 0) >>> 0) & 0xFF;
    dis = (((dis == null ? def : dis)) >>> 0) & 0xFF;
    const gdead = (gpcDef >> g) & 1, gdis = (gpcDis >> g) & 1;
    // Floorswept GPC: show fully masked (every healthy TPC in it is the
    // unlock prize). Powered GPC: live mask = runtime ∪ defective.
    const eff = gdis ? 0xFF : (def | dis);
    const ndef = pop(def), ndis = pop(eff);
    const recov = gdead ? 0 : ndis - ndef;
    const tpc_now = gdis ? 0 : 8 - pop(def | dis);
    const tpc_max = gdead ? 0 : 8 - ndef;
    const row = { gpc: g, available: true, def, dis, eff,
                  tpc_defective: ndef, tpc_recoverable: recov,
                  tpc_now, tpc_max,
                  sm_now: tpc_now * 2, sm_max: tpc_max * 2,
                  gpc_defective: gdead, gpc_disabled: gdis };
    gpcs.push(row);
    totals.have_data = true;
    totals.sm_now += row.sm_now;
    totals.sm_max += tpc_max * 2;
    totals.sm_defective += ndef * 2;
    totals.sm_recoverable += recov * 2;
    totals.tpc_defective += ndef;
    totals.tpc_recoverable += recov;
  }
  return { gpcs, totals };
}
function renderTpc() {
  const el = document.getElementById("tpcmap");
  const sh = D.shadow || {};
  if (sh.TPC_DEFECTIVE_GPC0 == null && sh.TPC_DISABLE_GPC0 == null &&
      sh.TPC_DISABLE_0 == null && !(D.tpc && D.tpc.totals.have_data)) {
    uiPaint("tpcmap", el, `<span class="note">Waiting for data from the card.</span>`);
    XT.sm = null; xTiles();
    return;
  }
  const T = (D.tpc && D.tpc.totals && D.tpc.totals.have_data) ? D.tpc : computeTpc();
  // Stock rows: the SAME extraction run over this card's own baseline.
  const TS = (curState === "stock" && STOCK) ? computeTpc(STOCK) : null;
  const gpcDef = sh.GPC_DEFECTIVE ?? 0;
  const tot = { sm_now: 0, sm_max: 0, tpc_def: 0, sm_def: 0,
                tpc_recov: 0, sm_recov: 0 };
  let html = "";
  for (const r of T.gpcs) {
    if (!r || !r.available) {
      html += `<div class="tpcrow"><div class="tpcglab">GPC${r ? r.gpc : "?"}` +
        `<span class="gstate">no data</span></div></div>`;
      continue;
    }
    const g = r.gpc;
    const gdead = (gpcDef >> g) & 1;
    const def = (r.def ?? 0) & 0xFF;   // silicon truth — same in every state
    let dis, gdis;
    if (curState === "stock") {
      // This card's own baseline (same extraction as NOW); no baseline
      // yet -> the now row, and the note says this dump is the record.
      const sr = TS ? TS.gpcs[g] : null;
      if (sr && sr.available) {
        dis = (sr.eff ?? ((sr.def ?? 0) | (sr.dis ?? 0))) & 0xFF;
        gdis = sr.gpc_disabled ? 1 : 0;
      } else { dis = (r.eff ?? ((r.def ?? 0) | (r.dis ?? 0))) & 0xFF;
               gdis = r.gpc_disabled ? 1 : 0; }
    } else if (curState === "intended") {
      dis = def; gdis = gdead;        // goal: everything not dead runs
    } else {
      dis = (r.eff ?? ((r.def ?? 0) | (r.dis ?? 0))) & 0xFF;
      gdis = r.gpc_disabled ? 1 : 0;
    }
    const eff = def | dis;
    const ndef = pop(def), ndis = pop(eff);
    const recov = Math.max(ndis - ndef, 0);
    const tpcMax = gdead ? 0 : 8 - ndef;
    const smNow = gdis ? 0 : (8 - ndis) * 2;
    const recovSm = gdead ? 0 : recov * 2;
    const gstate = gdead ? `<span class="gstate bad">defective</span>`
                 : gdis  ? `<span class="gstate warn">off</span>`
                         : `<span class="gstate ok">on</span>`;
    let cells = "";
    for (let t = 0; t < 8; t++) {
      const d = (def >> t) & 1, z = (eff >> t) & 1;
      const cls = d ? "dead" : (z ? "recov" : "on");
      const zLbl = curState === "stock"
        ? "disabled at first sight, healthy — the unlock prize"
        : "disabled, healthy — unlock headroom";
      cells += `<div class="tpccell ${cls}${(gdead || gdis) && !d ? " goff" : ""}" ` +
        `data-audit="tpc:${g}:${t}" ` +
        `title="GPC${g} TPC${t}: ${d ? "defective" : z ? zLbl : "enabled"}` +
        `${gdead ? " (GPC dead)" : gdis ? " (GPC floorswept)" : ""} — click for full audit">` +
        `<b>T${t}</b><span>${d ? "defect" : "2 SM"}</span></div>`;
    }
    html += `<div class="tpcrow">` +
      `<div class="tpcglab" data-audit="gpc:${g}" title="click for full GPC audit">GPC${g}${gstate}</div>` +
      `<div class="tpccells">${cells}</div>` +
      `<div class="tpcstat">` +
        `SM now <b>${smNow}</b> · ` +
        `after unlock <b class="${tpcMax ? "ok" : "bad"}">${tpcMax * 2}</b> · ` +
        `defective <b class="${ndef ? "bad" : ""}">${ndef * 2}</b>` +
        (recovSm ? ` · <span class="warn">${recovSm} can be unlocked</span>` : "") +
      `</div></div>`;
    tot.sm_now += smNow; tot.sm_max += tpcMax * 2;
    tot.tpc_def += ndef; tot.sm_def += ndef * 2;
    tot.tpc_recov += gdead ? 0 : recov; tot.sm_recov += recovSm;
  }
  XT.sm = tot; xTiles();
  html += `<details class="how"${(el.querySelector(".how") || {}).open ? " open" : ""}><summary>How this is read</summary>` +
    `<div><b>Card ${esc(D.serial || "?")} · ${esc(D.bdf || "?")}.</b> ` +
    `defective bits are this card's own silicon and are ` +
    `identical in all three states. ` +
    (curState === "stock"
      ? (STOCK
          ? `Stock is THIS card's own first-saved baseline (${esc(STOCK_NOTE)}). ` +
            `If this card was modified before this console first saw it, stock = state at first sight. ` +
            `The yellow cells are what the unlock recovers; a stock-vs-now difference is a real ` +
            `fuse change (campaign effect), never a template artifact.`
          : `No stock baseline recorded yet — this dump is the first record; the stock view shows ` +
            `the now state until a baseline is saved.`)
      : curState === "intended"
        ? `Intended = disable mask equals the card's defective mask: every unit that is not dead ` +
          `silicon runs. No yellow cells by definition.`
        : `Now reads: TPC defective from the FF words 0x8205C8/508/50C/514/564/5AC ` +
          `and 0x820B84/B80 (correct even for gated GPCs), live mask 0x820C38+gpc·4 ` +
          `(defective-union; a floorswept GPC's runtime word reads 0xFF — power ` +
          `artifact, shown fully masked). Yellow cells = still-disabled-but-healthy ` +
          `headroom; floorswept GPCs count their whole healthy half.`) +
    ` Post-unlock ceiling = (8 − defective TPC) × 2 SM per non-defective GPC. Cells in a ` +
    `floorswept/dead GPC are dimmed: their health is shown, but they only run once the GPC ` +
    `itself is enabled.</div></details>`;
  uiPaint("tpcmap", el, html);
}

// Proposed burns for the INTENDED state (tasks 26+27): the burn records
// that would bring the live disable masks to this card's defective masks.
// Words come from window.__suggestPlan and rows from
// window.__planRowAssignment — the SAME planner and the SAME free-row
// allocator that feed the "Suggested burns" card and the burn queue — so a
// proposed "row N" IS the row "Queue these burns" will assign (same dump,
// same plan order, same mirror setting). The queue button goes through
// window.__queueProposedBurns, the same queue path; nothing here re-derives
// encodings or rows. Recompute triggers: every state switch and every dump
// change (renderLive runs on each poll tick and after each new dump), so
// after a real burn moves NOW, the next dump shows fewer or no proposals.
// Renders ONLY in the intended state — never in NOW or STOCK.
// Task 32: every word carries a selection checkbox (default ON, except
// words already EFFECTIVE under last-wins, which default OFF); "Queue
// these burns" queues only the selected words through the same
// window.__queueSelectedPlan path the Suggested card uses — selection is
// shared state, so both lists always show the same checkboxes.
function renderProposedBurns() {
  const el = document.getElementById("proposed-burns");
  if (!el) return;
  if (curState !== "intended" || !(D.row_count > 0) || !D.shadow ||
      typeof window.__suggestPlan !== "function") {
    uiDisp(el, "none"); uiPaint("proposed-burns", el, ""); return;
  }
  uiDisp(el, "");
  const plan = window.__suggestPlan();
  const asg = typeof window.__planRowAssignment === "function"
    ? window.__planRowAssignment() : null;
  const hex = w => "0x" + w.toString(16).toUpperCase().padStart(8, "0");
  const words = plan.flatMap(p => (p.pair ? p.words : [p.word]));
  const sel = words.filter(w => window.__planWordSelected(w)).length;
  let html = `<h3>Proposed burns to reach INTENDED</h3>` +
    `<div class="note">badge meanings: see the <b>Tag legend</b> on the Glitch &amp; Burn tab.</div>` +
    `<div class="note"><b class="warn">PROPOSED — not burned; irreversible ` +
    `OTP writes pending a Goldilocks campaign.</b> These records would set ` +
    `the disable masks to the card's defective masks; nothing is written ` +
    `until a burn campaign runs. Tick the words to burn; already-present ` +
    `words (last record of their block already equals the word) start ` +
    `unticked.</div>`;
  if (asg && asg.noFree > 0)
    html += `<div class="note"><b class="bad">⚠ ${asg.noFree} of ${asg.rows.length} ` +
      `selected words have no blank row after their own block's last record — free ` +
      `space first; the queue will refuse to start until rows are available.</b></div>`;
  if (!plan.length) {
    html += `<div class="note">no burns proposed — card already at intended state</div>`;
  }
  let ai = 0;   // index into asg.rows — selected words only, same order as __planRowAssignment
  html += `<table class="pbtable"><thead><tr><th></th><th>Burn</th><th>Word</th>` +
    `<th>Target row</th><th>Field</th><th>Effect</th><th>Status</th></tr></thead><tbody>`;
  for (const p of plan) {
    const words = p.pair ? p.words : [p.word];
    html += words.map((w, wi) => {
      const f = window.__ffEffect(w);
      const st = lastWinsStatus(w);
      const on = window.__planWordSelected(w);
      // task 35c: a word already in the burn queue shows the queue's row,
      // not a fresh allocation — one word, one row.
      const inQ = burnQueue.some(q => q.word === w);
      const a = on && !inQ ? (asg ? asg.rows[ai++] : null) : null;
      const rowCell =
        !on ? `<span class="note">not selected</span>`
        : inQ ? `<span class="note">in queue — row shown there</span>`
        : !asg ? `<span class="note">rows pending</span>`
        : a === null ? `<b class="bad">NO FREE ROW (ch${ffDecode(w).ch}·b${ffDecode(w).blk})</b>`
        : `<b data-proprow="${a.row}${a.mirror ? "+" + (a.row + 1) : ""}">row ${a.row}${a.mirror ? ` + mirror ${a.row + 1}` : ""}</b>`;
      const statusCell =
        st && st.state === "present" ? `<span class="tag ok-tag">ALREADY PRESENT (row ${st.row})</span>`
        : st && st.state === "superseded" ? `<span class="tag over-tag">SUPERSEDED at row ${st.byRow}</span>`
        : `<span class="note">—</span>`;
      return `<tr class="pbrow${on ? "" : " pboff"}">` +
        `<td><input type="checkbox" class="psel" data-sel-word="${w}"${on ? " checked" : ""} ` +
          `title="include this word in the queue"></td>` +
        (wi === 0 ? `<td rowspan="${words.length}"><b>${esc(p.label)}</b><br>` +
          `<span class="note">${esc(p.recs)}</span></td>` : "") +
        `<td class="mono">${hex(w)}</td>` +
        `<td>${rowCell}</td>` +
        `<td class="note">${esc(f.key)}</td>` +
        (wi === 0 ? `<td rowspan="${words.length}" class="note">${esc(p.effect)}</td>` : "") +
        `<td>${statusCell}</td></tr>`;
    }).join("");
  }
  html += `</tbody></table>`;
  // task 39: disposition for disabled-but-not-defective fields we
  // deliberately do NOT propose, so the panel answers every mask.
  {
    const sh = D.shadow || {};
    const nv = (sh.NVLINK_DISABLE ?? 0) & ~(sh.NVLINK_DEFECTIVE ?? 0);
    if (nv) html += `<div class="note" style="margin-top:6px">Not proposed: ` +
      `NVLink disable ${fmt(nv)} — healthy but floorswept; this board has ` +
      `no NVLink connector, so the floorsweep is kept (reference cards kept it too).</div>`;
  }
  if (plan.length) {
    html += `<div class="frow" style="margin-top:8px">` +
      `<button class="btn" data-sel-all="1">select all</button>` +
      `<button class="btn" data-sel-all="0">select none</button>` +
      `<button class="btn go" id="proposed-queue">⤓ Queue these burns</button>` +
      `<span class="pill">${sel} of ${words.length} word(s) selected</span></div>`;
  }
  uiPaint("proposed-burns", el, html);
  el.querySelectorAll("[data-sel-word]").forEach(c => c.onchange = () => {
    window.__setPlanWordSelected(+c.dataset.selWord, c.checked);
  });
  el.querySelectorAll("[data-sel-all]").forEach(b => b.onclick = () => {
    window.__setAllPlanWordsSelected(b.dataset.selAll === "1");
  });
  const qb = document.getElementById("proposed-queue");
  if (qb) qb.onclick = () => window.__queueProposedBurns();
}

// stock baseline fetch (task 24): the present card's first-saved dump.
// null/absent -> the stock view falls back to the now state and says so.
async function fetchStock() {
  try {
    // The baseline must belong to the card whose DATA is displayed, not
    // the picker: prefer the loaded dump's board serial (the baseline key),
    // fall back to the selector's bdf when no dump is loaded.
    const s = (typeof D !== "undefined" && D && D.serial) ? String(D.serial) : "";
    const b = localStorage.getItem("ga100.bdf") || "";
    const qs = s ? "?serial=" + encodeURIComponent(s)
                 : (b ? "?bdf=" + encodeURIComponent(b) : "");
    const r = await fetch("/api/stock" + qs, { cache: "no-store" });
    const j = await r.json();
    STOCK = j.stock || null;
    STOCK_NOTE = j.provenance || j.reason || "";
    if (curState === "stock") { renderTopo(); renderTpc(); }
  } catch (e) { /* static page or service down: stock view shows now-state */ }
}

// unit audit ---------------------------------------------------------------
// Click any GPC / FBP / TPC tile: every dump record that holds a bit against
// that unit, sorted by impact. Rows are ONLY added when the register actually
// has a bit set for this unit — zero/no-impact registers are not listed.
// Effective FBPA/FBIO disable mirrors (0x820C18/0x820C14) are shown only
// when the unit is defective, as corroboration that the mask covers it.
const AOFF = {
  GPC_DISABLE: 0x820350, FBP_DISABLE: 0x820364, FBPA_DISABLE: 0x820368,
  GPC_DEFECTIVE: 0x8205C4, FBP_DEFECTIVE: 0x8205CC, FBPA_DEFECTIVE: 0x8205D0,
  STATUS_OPT_GPC: 0x820C1C, STATUS_OPT_FBP: 0x820D38,
  TPC_DEF: 0x820760, TPC_DIS: 0x820C38, CTRL_TPC: 0x820A40,
  FBPA_DIS_EFF: 0x820C18, FBIO_DIS_EFF: 0x820C14,
};
const hx = o => "0x" + o.toString(16).toUpperCase().padStart(6, "0");
function auditWord(off, key) {
  const sh = D.shadow || {};
  if (sh[key] != null) return { v: sh[key] >>> 0, src: "shadow." + key };
  const hv = (D.hexnonzero || []).find(([o]) => o === off);
  if (hv) return { v: hv[1] >>> 0, src: "hex window @ " + hx(off) };
  return { v: null, src: "not captured in this dump" };
}
function tpcWord(g, which) {   // which: "def" | "dis"
  const sh = D.shadow || {};
  const hw = D.hexnonzero || [];
  if (which === "def") {
    // FF-region defect word is ground truth (valid for gated GPCs too)
    const fv = hw.find(([o]) => o === TPC_FFDEF[g]);
    if (fv) return { v: fv[1] >>> 0, src: "hex window @ " + hx(TPC_FFDEF[g]) + " — FF defective word" };
    const k = "TPC_DEFECTIVE_GPC" + g;
    if (sh[k] != null) return { v: sh[k] >>> 0, src: "shadow." + k };
  } else {
    const k = "TPC_DISABLE_GPC" + g;
    if (sh[k] != null) return { v: sh[k] >>> 0, src: "shadow." + k };
    const dv = hw.find(([o]) => o === AOFF.TPC_DIS + 4 * g);
    if (dv) return { v: dv[1] >>> 0, src: "hex window @ " + hx(AOFF.TPC_DIS + 4 * g) };
  }
  return { v: null, src: "not captured in this dump" };
}
function ffBlockRecords(blk) {
  // All chain-1 records for a fuse block, row-ordered. OPT_* record data is
  // NOT a raw disable mask: decoded mask = (data >> 3) & width.
  const out = [];
  const de = ffDecEnd();
  for (const k of Object.keys(D.rows || {})) {
    const r = +k, v = D.rows[k];
    if (r < 222 || r > de || typeof v !== "number" || v === 0 || v === 0xFFFFFFFF) continue;
    const f = ffDecode(v);
    if (f.ch === 1 && f.blk === blk) out.push({ r, iff: f.iff, data: f.data });
  }
  out.sort((a, b) => a.r - b.r);
  return out;
}
function maskBits(m) { const b = []; for (let i = 0; i < 12; i++) if ((m >> i) & 1) b.push(i); return b; }
function timelineHtml(kind, unit) {
  const isGpc = kind === "gpc";
  const blk = isGpc ? 8 : 19;
  const width = isGpc ? 0xFF : 0xFFF;
  const nm = (isGpc ? "GPC" : "FBP") + unit;
  const recs = ffBlockRecords(blk);
  if (!recs.length) return "";
  let prev = null;
  let html = `<div class="note" style="margin-top:12px"><b>Record timeline — ${nm}</b> · ` +
    `chain 1 · block ${blk} · decoded mask = data &gt;&gt; 3 · last record wins</div><div class="tl">`;
  for (const rec of recs) {
    const mask = (rec.data >>> 3) & width;
    const bit = (mask >>> unit) & 1;
    let cls, st, sc;
    if (rec.iff) { cls = "s-iff"; sc = "n"; st = "IFF — invalidation record (refused by newer fuse logic)"; }
    else if (bit && prev !== 1) { cls = "s-dis"; sc = "d"; st = nm + " DISABLED here"; }
    else if (bit) { cls = "s-dis2"; sc = "d"; st = nm + " still disabled (no change)"; }
    else if (prev === 1) { cls = "s-en"; sc = "e"; st = nm + " RE-ENABLED here — this is the unlock record"; }
    else { cls = "s-none"; sc = "n"; st = nm + " not touched by this record"; }
    const last = rec === recs[recs.length - 1] && !rec.iff;
    html += `<div class="tlstep ${cls}"><span class="tlnode">${rec.iff ? "⚡" : "●"}</span>` +
      `<div class="tlbody">row <b>${rec.r}</b> · ${rec.iff ? "IFF" : "FF"} · ` +
      `data <span class="mono">0x${rec.data.toString(16).toUpperCase().padStart(4, "0")}</span> → ` +
      `mask <span class="mono">0x${mask.toString(16).toUpperCase()}</span> {${maskBits(mask).join(",")}}` +
      ` <span class="tlst ${sc}">${st}</span>` +
      (last ? ` <span class="tag">LAST — EFFECTIVE</span>` : "") + `</div></div>`;
    if (!rec.iff) prev = bit;
  }
  // reconcile with the live gate register
  const lw = auditWord(isGpc ? AOFF.GPC_DISABLE : AOFF.FBP_DISABLE,
                      isGpc ? "GPC_DISABLE" : "FBP_DISABLE");
  if (lw.v != null) {
    const lb = (lw.v >>> unit) & 1;
    const defW = auditWord(isGpc ? AOFF.GPC_DEFECTIVE : AOFF.FBP_DEFECTIVE,
                          isGpc ? "GPC_DEFECTIVE" : "FBP_DEFECTIVE");
    const unitDead = defW.v != null && ((defW.v >>> unit) & 1);
    const lastRec = recs.filter(r => !r.iff).pop();
    const fuseBit = lastRec ? (((lastRec.data >>> 3) & width) >>> unit) & 1 : null;
    const agree = fuseBit == null || fuseBit === lb;
    const gateNote = unitDead
      ? `— but ${nm} is DEFECTIVE silicon: the hardware gate dominates, the register value is moot.`
      : agree ? "— consistent with the last fuse record"
              : "DIFFERS from the fuse-replayed mask: the live register was changed after boot (unlock/clear). " +
                "The live register is what actually gates the unit right now.";
    html += `<div class="tlstep tlive"><span class="tlnode">▼</span><div class="tlbody">` +
      `live <span class="mono">${isGpc ? "GPC_DISABLE" : "FBP_DISABLE"}</span> = ` +
      `<span class="mono">${fmt(lw.v)}</span> → ${nm} register-level ` +
      `<b class="${lb ? "warn" : unitDead ? "bad" : "ok"}">${lb ? "DISABLED" : "ENABLED"}</b> ` +
      `<span class="tlst ${unitDead ? "d" : agree ? "e" : "d"}">${gateNote}</span></div></div>`;
  }
  return html + `</div>`;
}
function arow(sev, reg, off, w, bit, impact, interp, bv) {
  return { sev, reg, off, val: w.v, src: w.src,
           bit: bit == null ? null : bit,
           bitval: bv !== undefined ? bv
             : (bit == null || w.v == null) ? null : (w.v >>> bit) & 1,
           impact, interp };
}
function auditFor(kind, g, t) {
  const rows = [];
  let title, verdict;
  if (kind === "gpc") {
    title = "GPC" + g + " — full register audit";
    const d = auditWord(AOFF.GPC_DEFECTIVE, "GPC_DEFECTIVE");
    const z = auditWord(AOFF.GPC_DISABLE, "GPC_DISABLE");
    const dead = d.v != null && ((d.v >>> g) & 1);
    const dis  = z.v != null && ((z.v >>> g) & 1);
    if (dead) rows.push(arow(0, "GPC_DEFECTIVE", AOFF.GPC_DEFECTIVE, d, g,
      "HARDWARE GATE — unit cannot run, enforced in silicon. No burn, write or driver action can re-enable it.",
      `bit ${g} SET → GPC${g} is dead silicon (fuse-derived). No burn can re-enable it.`));
    if (dis) rows.push(arow(1, "GPC_DISABLE", AOFF.GPC_DISABLE, z, g,
      dead ? "GATES (already dead) — clearing this mask changes nothing; the silicon behind it is dead."
           : "BOOT GATE — holds the unit off at boot. This is THE unlock lever: clearing it (fuse append) re-enables the GPC.",
      dead ? `bit ${g} SET → floorsweep mask, consistent with the defect.`
           : `bit ${g} SET → floorswept at boot but silicon is healthy — re-enableable.`));
    const st = auditWord(AOFF.STATUS_OPT_GPC, "STATUS_OPT_GPC");
    if (st.v != null && ((st.v >>> g) & 1)) rows.push(arow(2, "STATUS_OPT_GPC",
      AOFF.STATUS_OPT_GPC, st, g,
      "OBSERVES ONLY — read-only boot latch. Proves what the fuse logic actually applied; gating itself comes from the mask registers, not this one.",
      `bit ${g} SET → fuse replay confirms GPC${g} disabled at boot (the latch to watch after a burn).`));
    const td = tpcWord(g, "def"), tz = tpcWord(g, "dis");
    const defM = td.v ?? 0, effM = (tz.v ?? defM) | defM;
    if (defM !== 0) rows.push(arow(0, "TPC_DEFECTIVE_GPC" + g, TPC_FFDEF[g], td, null,
      `HARDWARE GATE per TPC — each set bit permanently removes 2 SM (${pop(defM) * 2} SM lost) from this GPC. Irreversible.`,
      `defective TPCs {${bitsOf(defM).join(",")}} → ${pop(defM) * 2} SM permanently lost in this GPC`));
    const headroom = effM & ~defM;
    if (headroom !== 0) rows.push(arow(1, "TPC_DISABLE_GPC" + g, AOFF.TPC_DIS + 4 * g, tz, null,
      `BOOT GATE per TPC — each set bit holds 2 SM off (${pop(headroom) * 2} SM). Recoverable: this is the unlock headroom.`,
      `disabled-but-healthy TPCs {${bitsOf(headroom).join(",")}} → ${pop(headroom) * 2} SM unlock headroom`));
    const ct = auditWord(AOFF.CTRL_TPC + 4 * g, "CTRL_TPC_GPC" + g);
    if (ct.v != null && ct.v !== 0) rows.push(arow(2, "CTRL_TPC_GPC" + g, AOFF.CTRL_TPC + 4 * g, ct, null,
      "NO GATING on current state — control word loaded by fuse logic/driver at boot (0xFF = all 8 TPCs under control). " +
      "The effective TPC gate is the disable array at 0x820C38, not this register. Write-tested: rejected at DSOV=1, " +
      "cannot be changed now. Caution: on stock 170HX the driver writes 0xFF here as part of the floorsweep — but on a " +
      "running card all healthy TPCs still execute with 0xFF here, confirming it is a control bitmap, not the effective mask.",
      `non-zero control word ${fmt(ct.v)} captured (register is closed at DSOV=1 — informational)`));
    for (const rec of ffBlockRecords(8)) {
      const m = (rec.data >>> 3) & 0xFF;
      if (!((m >>> g) & 1)) continue;   // decoded mask must act on this GPC
      rows.push(arow(2, "FF record · OPT_GPC_DISABLE",
        null, { v: rec.data, src: "fuse row " + rec.r }, g,
        "DISABLES this unit at boot — the decoded mask (data>>3) holds bit " + g +
        ". To change behavior you must append a newer record (burn); editing registers won't override fuse history.",
        `${rec.iff ? "IFF (invalidation) " : "FF "}chain1·block8 data=0x${rec.data.toString(16).toUpperCase()} ` +
        `→ mask 0x${m.toString(16).toUpperCase()} bit ${g} SET → this record floorswept GPC${g} (last record per block wins)`, 1));
    }
    verdict = dead ? `<b class="bad">DEAD</b> — GPC${g} is dead silicon; every bit above is consistent with that.`
      : dis ? `<b class="warn">FLOORSWEPT</b> — GPC${g} is disabled by mask but silicon is healthy.`
      : (defM !== 0 || headroom !== 0)
        ? `<b class="ok">ACTIVE</b> — GPC${g} itself is enabled; ` +
          `defects live at TPC granularity inside it (see DEAD rows above).`
        : `<b class="ok">ACTIVE</b> — no register in this dump holds a bit against GPC${g}.`;
  } else if (kind === "tpc") {
    title = `GPC${g} · TPC${t} — full register audit (2 SM)`;
    const td = tpcWord(g, "def"), tz = tpcWord(g, "dis");
    const dead = td.v != null && ((td.v >>> t) & 1);
    const dis  = tz.v != null && ((tz.v >>> t) & 1);
    if (dead) rows.push(arow(0, "TPC_DEFECTIVE_GPC" + g, TPC_FFDEF[g], td, t,
      "HARDWARE GATE — these 2 SM cannot ever run. Enforced in silicon; no burn or write changes it.",
      `bit ${t} SET → TPC${t} in GPC${g} is dead silicon. Its 2 SM can never run.`));
    if (dis && !dead) rows.push(arow(1, "TPC_DISABLE_GPC" + g, AOFF.TPC_DIS + 4 * g, tz, t,
      "BOOT GATE — 2 SM held off at boot but silicon is healthy. Clearing this bit (fuse append) is the unlock action that gains 2 SM.",
      `bit ${t} SET but NOT defective → disabled-but-healthy: 2 SM recoverable headroom.`));
    if (dis && dead) rows.push(arow(2, "TPC_DISABLE_GPC" + g, AOFF.TPC_DIS + 4 * g, tz, t,
      "REDUNDANT GATE — the defect already blocks these 2 SM; this bit adds no further restriction and clearing it gains nothing.",
      `bit ${t} also set in the disable array — consistent with the defect.`));
    const gd = auditWord(AOFF.GPC_DEFECTIVE, "GPC_DEFECTIVE");
    const gz = auditWord(AOFF.GPC_DISABLE, "GPC_DISABLE");
    if (gd.v != null && ((gd.v >>> g) & 1)) rows.push(arow(3, "GPC_DEFECTIVE",
      AOFF.GPC_DEFECTIVE, gd, g,
      "GATES UPSTREAM (dead) — parent GPC is dead silicon; this TPC cannot run regardless of its own health.",
      `parent GPC${g} is defective — this TPC cannot run regardless of its own health.`));
    else if (gz.v != null && ((gz.v >>> g) & 1)) rows.push(arow(3, "GPC_DISABLE",
      AOFF.GPC_DISABLE, gz, g,
      "GATES UPSTREAM (re-enableable) — parent GPC is floorswept; this TPC's 2 SM are counted in the GPC-level unlock prize, not separately.",
      `parent GPC${g} is floorswept — this TPC only runs once the GPC itself is enabled.`));
    verdict = dead ? `<b class="bad">DEAD</b> — TPC${t} is defective silicon.`
      : dis ? `<b class="warn">HEADROOM</b> — healthy silicon, disabled; 2 SM recoverable.`
            : `<b class="ok">ENABLED</b> — no register holds a bit against this TPC.`;
  } else {   // fbp
    const f = g;
    title = "FBP" + f + " — full register audit";
    const fd = auditWord(AOFF.FBP_DEFECTIVE, "FBP_DEFECTIVE");
    const fz = auditWord(AOFF.FBP_DISABLE, "FBP_DISABLE");
    const dead = fd.v != null && ((fd.v >>> f) & 1);
    const dis = fz.v != null && ((fz.v >>> f) & 1);
    if (dead) rows.push(arow(0, "FBP_DEFECTIVE", AOFF.FBP_DEFECTIVE, fd, f,
      "HARDWARE GATE — the HBM stack behind this FBP is absent. −8 GB permanently; no burn can create silicon.",
      `bit ${f} SET → FBP${f} is dummy/missing silicon (no HBM stack). Never usable, −8 GB.`));
    if (dis) rows.push(arow(1, "FBP_DISABLE", AOFF.FBP_DISABLE, fz, f,
      dead ? "GATES (already dead) — clearing this mask gains nothing; there is no memory behind it."
           : "BOOT GATE — 8 GB held off at boot but silicon is healthy. Clearing it (fuse append) is the unlock action that gains 8 GB.",
      dead ? `bit ${f} SET → floorsweep consistent with the defect.`
           : `bit ${f} SET → floorswept but healthy — re-enableable (+8 GB).`));
    const st = auditWord(AOFF.STATUS_OPT_FBP, "STATUS_OPT_FBP");
    if (st.v != null && ((st.v >>> f) & 1)) rows.push(arow(2, "STATUS_OPT_FBP",
      AOFF.STATUS_OPT_FBP, st, f,
      "OBSERVES ONLY — read-only boot latch. Proves what the fuse logic applied; the gate itself is FBP_DISABLE.",
      `bit ${f} SET → fuse replay confirms FBP${f} disabled at boot.`));
    const ad = auditWord(AOFF.FBPA_DEFECTIVE, "FBPA_DEFECTIVE");
    const az = auditWord(AOFF.FBPA_DISABLE, "FBPA_DISABLE");
    const fbpaDead = [];
    for (const b of [2 * f, 2 * f + 1])
      if (ad.v != null && ((ad.v >>> b) & 1)) {
        fbpaDead.push(b);
        rows.push(arow(0, "FBPA_DEFECTIVE", AOFF.FBPA_DEFECTIVE, ad, b,
          `HARDWARE GATE — FBPA${b} (one 4 GB channel inside FBP${f}) is dead. Half of this FBP's capacity is permanently gone.`,
          `bit ${b} SET → FBPA${b} (inside FBP${f}) is defective.`));
      }
    for (const b of [2 * f, 2 * f + 1])
      if (az.v != null && ((az.v >>> b) & 1) && !fbpaDead.includes(b))
        rows.push(arow(1, "FBPA_DISABLE", AOFF.FBPA_DISABLE, az, b,
          `BOOT GATE — FBPA${b} channel held off but healthy; re-enableable together with its parent FBP (FBP+FBPA must be burned together).`,
          `bit ${b} SET → FBPA${b} floorswept but healthy.`));
    // effective disable mirrors: shown ONLY when the unit is defective (policy)
    if (fbpaDead.length || dead) {
      const ae = auditWord(AOFF.FBPA_DIS_EFF, "FBPA_DISABLE_EFF");
      const ie = auditWord(AOFF.FBIO_DIS_EFF, "FBIO_DIS_EFF");
      if (ae.v != null) rows.push(arow(2, "FBPA_DISABLE_EFF", AOFF.FBPA_DIS_EFF, ae, null,
        "HARDWARE-APPLIED MIRROR — the mask the memory controller actually enforces. Read-only consequence, not a burn target; confirms the defect is covered.",
        `hardware-applied FBPA disable ${fmt(ae.v)} — corroborates the defective FBPA bits.`));
      if (ie.v != null) rows.push(arow(2, "FBIO_DISABLE_EFF", AOFF.FBIO_DIS_EFF, ie, null,
        "HARDWARE-APPLIED MIRROR — FBIO is the complete mask (FBPA alone can miss bits). Read-only consequence; confirms full coverage of the defect.",
        `hardware-applied FBIO disable ${fmt(ie.v)} — FBIO is the complete mask (FBPA alone can miss bits).`));
    }
    for (const rec of ffBlockRecords(19)) {
      const m = (rec.data >>> 3) & 0xFFF;
      if (!((m >>> f) & 1)) continue;   // decoded mask must act on this FBP
      rows.push(arow(2, "FF record · OPT_FBP_DISABLE",
        null, { v: rec.data, src: "fuse row " + rec.r }, f,
        "DISABLES this unit at boot — the decoded mask (data>>3) holds bit " + f +
        ". To change behavior you must append a newer record (burn); register edits won't override fuse history.",
        `${rec.iff ? "IFF (invalidation) " : "FF "}chain1·block19 data=0x${rec.data.toString(16).toUpperCase()} ` +
        `→ mask 0x${m.toString(16).toUpperCase()} bit ${f} SET → this record floorswept FBP${f} (last record per block wins)`, 1));
    }
    verdict = dead ? `<b class="bad">DEAD</b> — FBP${f} is missing silicon.`
      : dis ? `<b class="warn">FLOORSWEPT</b> — FBP${f} disabled by mask but healthy.`
            : `<b class="ok">ACTIVE</b> — no register in this dump holds a bit against FBP${f}.`;
  }
  rows.sort((x, y) => (x.sev - y.sev) || ((x.off ?? 0) - (y.off ?? 0)));
  return { title, verdict, rows };
}
const SEV_TAG = ["DEAD", "DISABLED", "CORROBORATION", "CONTEXT"];
let auditOpener = null;  // B12: element to hand focus back to on close
function openAudit(kind, g, t) {
  const a = auditFor(kind, g, t);
  let html = `<button class="btn auditclose" id="auditclose">close ✕</button>` +
    `<h3>${esc(a.title)}</h3><div class="verdictline">${a.verdict}</div>`;
  if (!a.rows.length) {
    html += `<div class="note">No register in this dump holds a bit against this unit — ` +
      `nothing is disabling or killing it.</div>`;
  } else {
    html += `<table><tr><th>class</th><th>register</th><th>offset</th><th>value</th>` +
      `<th>bit</th><th>source</th><th>impact of this value</th><th>interpretation</th></tr>`;
    for (const r of a.rows) {
      html += `<tr class="sev${r.sev}"><td><span class="tag ${r.sev === 0 ? "b-tag" : ""}">` +
        `${SEV_TAG[r.sev]}</span></td><td class="mono">${esc(r.reg)}</td>` +
        `<td class="mono note">${r.off == null ? "—" : hx(r.off)}</td>` +
        `<td class="mono">${r.val == null ? "—" : fmt(r.val)}</td>` +
        `<td class="mono">${r.bit == null ? "word" : r.bit + " = " + r.bitval}</td>` +
        `<td class="note">${esc(r.src)}</td><td>${r.impact}</td><td>${r.interp}</td></tr>`;
    }
    html += `</table>`;
  }
  if (kind === "gpc" || kind === "fbp") html += timelineHtml(kind, g);
  document.getElementById("audit").innerHTML = html;
  auditOpener = document.activeElement;
  document.getElementById("auditbg").classList.add("open");
  document.getElementById("auditclose").onclick = closeAudit;
  document.getElementById("auditclose").focus();  // B12: focus into the dialog
}
function closeAudit() {
  document.getElementById("auditbg").classList.remove("open");
  const el = auditOpener && document.contains(auditOpener) ? auditOpener : null;
  // Chromium keeps focus on the just-hidden close button and body.focus() is a
  // no-op over it — blur first, then restore to the opener.
  const cur = document.activeElement;
  if (cur && cur !== el && cur.blur) cur.blur();
  if (el) el.focus();
  auditOpener = null;
}
document.addEventListener("click", e => {
  if (e.target.closest("#auditclose")) return;
  if (e.target.id === "auditbg") { closeAudit(); return; }
  const el = e.target.closest("[data-audit]");
  if (el) {
    const p = el.dataset.audit.split(":");
    openAudit(p[0], +p[1], p[2] == null ? null : +p[2]);
  }
});
document.addEventListener("keydown", e => {
  const bg = document.getElementById("auditbg");
  if (e.key === "Escape") { closeAudit(); return; }
  if (e.key !== "Tab" || !bg.classList.contains("open")) return;
  // B12: keep Tab cycling inside the open dialog (background stays untabbable).
  const f = [...bg.querySelectorAll("button, [href], input, select, textarea, " +
    "[tabindex]:not([tabindex='-1'])")].filter(el => el.offsetParent !== null);
  if (!f.length) return;
  const first = f[0], last = f[f.length - 1];
  const inside = bg.contains(document.activeElement);
  if (e.shiftKey && (!inside || document.activeElement === first)) {
    e.preventDefault(); last.focus();
  } else if (!e.shiftKey && (!inside || document.activeElement === last)) {
    e.preventDefault(); first.focus();
  }
});

// shadow registers -------------------------------------------------------
function renderShadow() {
  const SHOFF = {
    GPC_DISABLE: [0x820350, "floorsweep — GPCs disabled at boot"],
    GPC_DEFECTIVE: [0x8205C4, "dead GPCs — real silicon, cannot be re-enabled"],
    FBP_DISABLE: [0x820364, "floorsweep — FBPs disabled at boot"],
    FBP_DEFECTIVE: [0x8205CC, "dummy stacks — missing silicon"],
    FBPA_DISABLE: [0x820368, "per-FBPA floorsweep"],
    FBPA_DEFECTIVE: [0x8205D0, "per-FBPA defects"],
    FBIO_DEFECTIVE: [0x8205D4, "per-FBIO defects (memory subpartitions)"],
    NVLINK_DISABLE: [0x820684, "NVLink floorsweep"],
    NVLINK_DEFECTIVE: [0x82068C, ""],
    PES_DEFECTIVE: [0x820698, "dead PES units"],
    ROP_L2_DEFECTIVE: [0x8205E8, "dead ROP/L2 slices"],
    SYS_PIPE_DEFECTIVE: [0x8203AC, "dead sys-pipe units"],
    STATUS_OPT_GPC: [0x820C1C, "replayed GPC option status — the latch to watch after a burn"],
    STATUS_OPT_FBP: [0x820D38, "replayed FBP option status — the latch to watch after a burn"],
  };
  const sh = D.shadow || {};
  let html = "<table><tr><th>register</th><th>offset</th><th>value</th><th>bits set</th><th>meaning</th></tr>";
  for (const [k, [off, note]] of Object.entries(SHOFF)) {
    const v = sh[k], part = (/^(GPC|FBPA|FBP|NVLINK)_DISABLE$/.exec(k) || /^STATUS_OPT_(GPC|FBP)$/.exec(k) || [])[1];
    const wrong = part && v != null && ((sh[part + "_DEFECTIVE"] ?? 0) & ~v) !== 0;
    html += `<tr data-key="shadow.${k}"><td class="mono">${k}</td>` +
      `<td class="mono note">0x${off.toString(16).toUpperCase().padStart(6, "0")}</td>` +
      `<td class="mono ${wrong ? "bad" : ""}">${v == null ? "—" : fmt(v)}</td>` +
      `<td class="mono">{${bitsOf(v).join(",")}}</td><td class="note">${note}</td></tr>`;
  }
  for (let i = 0; i < 8; i++) {
    const d = sh["TPC_DEFECTIVE_GPC" + i];
    const z = sh["TPC_DISABLE_GPC" + i];
    const legacy = sh["TPC_DISABLE_" + i];   // pre-2026-11-19: held 0x820760
    if (d == null && z == null && legacy == null) continue;
    const dv = d != null ? d : legacy;
    html += `<tr><td class="mono">TPC_DEFECTIVE_GPC${i}</td>` +
      `<td class="mono note">0x${(0x820760 + i * 4).toString(16).toUpperCase()}</td>` +
      `<td class="mono">${dv == null ? "—" : fmt(dv)}</td>` +
      `<td class="mono">{${bitsOf(dv).join(",")}}</td>` +
      `<td class="note">dead TPCs in GPC${i} (bit = TPC, 2 SM each)</td></tr>`;
    if (z != null) html += `<tr><td class="mono">TPC_DISABLE_GPC${i}</td>` +
      `<td class="mono note">0x${(0x820C38 + i * 4).toString(16).toUpperCase()}</td>` +
      `<td class="mono">${fmt(z)}</td><td class="mono">{${bitsOf(z).join(",")}}</td>` +
      `<td class="note">effective TPC disable — extra bits over defective = unlock headroom</td></tr>`;
  }
  uiPaint("shadow", document.getElementById("shadow"), html + "</table>");
}

// fuse rows --------------------------------------------------------------
const pairedWith = {};
function computePairs() {
  for (const k of Object.keys(pairedWith)) delete pairedWith[k];
  const keys = Object.keys(D.rows || {}).map(Number).sort((a, b) => a - b);
  for (const r of keys) {
    if (r % 2 === 0) {
      const a = D.rows[r], b = D.rows[r + 1];
      if (typeof a === "number" && typeof b === "number" && a === b) {
        pairedWith[r] = r + 1; pairedWith[r + 1] = r;
      }
    }
  }
}
// rows 488-511 are saved apart from the rest of the dump
// all ones is an unused row, except in the P2P pair, where it is the burned value
const isBlank = (r, v) => typeof v !== "number" || v === 0 ||
  (v === 0xFFFFFFFF && !((D.p2p_rows || {}).rows || []).includes(r));
const allRows = () => ({ ...(D.rows || {}), ...(D.tail_rows || {}) });
let rowFilter = "nonblank", rowSearch = "", selRow = null;
const FILTERS = [["nonblank", "Non-blank"], ["records", "FF records"], ["all", "All rows"],
                 ["MAIN", "MAIN"], ["FPF", "FPF"], ["FF", "FF"], ["START", "Startup"]];
function wireRowBtns() {
  const rowBtns = document.getElementById("rowbtns");
  rowBtns.innerHTML = FILTERS.map(([k, l]) =>
    `<button class="btn ${k === rowFilter ? "on" : ""}" data-f="${k}">${l}</button>`).join("");
  rowBtns.querySelectorAll("button").forEach(b => b.onclick = () => {
    rowFilter = b.dataset.f;
    rowBtns.querySelectorAll("button").forEach(x => x.classList.toggle("on", x === b));
    renderRows();
  });
  document.getElementById("search").oninput = e => {
    rowSearch = e.target.value.trim().toLowerCase(); renderRows(); };
}
function rowVisible(r) {
  const v = allRows()[r];
  const blank = isBlank(r, v);
  if (rowFilter === "nonblank" && blank) return false;
  if (rowFilter === "records" && !(regionOf(r).name === "FF" && !blank)) return false;
  if (["MAIN", "FPF", "FF", "START"].includes(rowFilter) && regionOf(r).name !== rowFilter) return false;
  if (rowSearch) {
    const hay = (r + " " + (typeof v === "number" ? fmt(v) : String(v))).toLowerCase();
    if (!hay.includes(rowSearch)) return false;
  }
  return true;
}
function renderRows() {
  computePairs();
  const all = allRows(), p2p = D.p2p_rows || {};
  const keys = Object.keys(all).map(Number).sort((a, b) => a - b);
  const vis = keys.filter(rowVisible);
  let html = "<table><tr><th>row</th><th>region</th><th>value</th><th>decode</th><th>notes</th></tr>";
  for (const r of vis) {
    const v = all[r];
    const reg = regionOf(r);
    const blank = isBlank(r, v);
    const dec = [];
    if (reg.name === "FF" && typeof v === "number" && !blank) {
      const f = ffDecode(v);
      dec.push(`<span class="tag">${f.iff ? "IFF" : "FF"} ch${f.ch}·b${f.blk}·d0x${f.data.toString(16)}</span>`);
    }
    const notes = [];
    if (r === 0 && v === 0x53557C3D) notes.push(`<span class="tag">known-good signature</span>`);
    if ((p2p.rows || []).includes(r)) notes.push(`<span class="tag">${p2p.state === "burned" ? "P2P: burned" : p2p.state === "factory" ? "P2P: not burned" : "P2P: unknown value"}</span>`);
    if (pairedWith[r] !== undefined) notes.push(`<span class="tag">pair ≡ ${pairedWith[r]}</span>`);
    if (typeof v !== "number") notes.push(`<span class="tag">${esc(v)}</span>`);
    html += `<tr class="rowline ${r === selRow ? "sel" : ""} ${blank ? "blankrow" : ""}" data-r="${r}">` +
      `<td class="mono">${r}</td><td class="reg-${reg.name}">${reg.name}</td>` +
      `<td class="mono">${typeof v === "number" ? fmt(v) : esc(v)}</td>` +
      `<td>${dec.join(" ")}</td><td>${notes.join(" ")}</td></tr>`;
  }
  uiPaint("rowtable", document.getElementById("rowtable"), html + "</table>");
  document.getElementById("rowcount").textContent = `${vis.length} rows shown`;
  document.getElementById("rowtable").querySelectorAll("tr.rowline").forEach(tr =>
    tr.onclick = () => { selRow = +tr.dataset.r; renderRows(); renderDetail(selRow); });
  syncActiveRow();
}

// B16: keyboard access to the row table. The scroll container is a single tab
// stop (roving active row) instead of 488 tab stops — see design note in
// rev-05-fix4.md. Enter/Space selects the active row exactly like a click.
let activeRow = null;
function syncActiveRow() {
  const rows = [...document.getElementById("rowtable").querySelectorAll("tr.rowline")];
  const has = r => rows.some(tr => +tr.dataset.r === r);
  if (has(selRow)) activeRow = selRow;
  else if (!has(activeRow)) activeRow = rows.length ? +rows[0].dataset.r : null;
  rows.forEach(tr => tr.classList.toggle("rowact", +tr.dataset.r === activeRow));
}
(function () {
  const box = document.getElementById("rowtable");
  box.addEventListener("keydown", e => {
    const rows = [...box.querySelectorAll("tr.rowline")];
    if (!rows.length) return;
    let i = rows.findIndex(tr => +tr.dataset.r === activeRow);
    if (i < 0) i = 0;
    let j = null;
    if (e.key === "ArrowDown") j = Math.min(i + 1, rows.length - 1);
    else if (e.key === "ArrowUp") j = Math.max(i - 1, 0);
    else if (e.key === "Home") j = 0;
    else if (e.key === "End") j = rows.length - 1;
    else if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      selRow = +rows[i].dataset.r; renderRows(); renderDetail(selRow);
      return;
    } else return;
    e.preventDefault();
    activeRow = +rows[j].dataset.r;
    rows.forEach(tr => tr.classList.toggle("rowact", +tr.dataset.r === activeRow));
    rows[j].scrollIntoView({ block: "nearest" });
  });
})();
function renderDetail(r) {
  const v = allRows()[r], el = document.getElementById("detail");
  el.style.display = "block";
  if (typeof v !== "number") { el.innerHTML = `<b class="mono">row ${r}</b> — ${esc(v)}`; return; }
  const reg = regionOf(r);
  let cells = "";
  for (let i = 31; i >= 0; i--) {
    const set = (v >>> i) & 1;
    cells += `<span class="bitcell ${set ? "bitset" : ""}" title="bit ${i}">${i}</span>`;
  }
  let extra = "";
  if (reg.name === "FF" && v !== 0 && v !== 0xFFFFFFFF) {
    const f = ffDecode(v);
    extra += `<div class="note" style="margin-top:4px">FF record decode (verified field map): ` +
      `chain=<span class="mono">${f.ch}</span> ` +
      (f.iff ? `<b class="warn">IFF (invalidation)</b> ` : "") +
      `block=<span class="mono">${f.blk}</span> ` +
      `data=<span class="mono">0x${f.data.toString(16).toUpperCase().padStart(4, "0")}</span>` +
      (f.ch === 1 && f.blk === 19 ? " → FBP_DISABLE" : "") +
      (f.ch === 1 && f.blk === 8 ? " → GPC_DISABLE" : "") +
      ` · last record per block wins</div>`;
  }
  el.innerHTML = `<b class="mono">row ${r}</b> <span class="tag">${reg.name}</span> ` +
    `<span class="mono">${fmt(v)}</span> ${pairedWith[r] !== undefined ? `<span class="note">(pair of row ${pairedWith[r]})</span>` : ""}` +
    `<div class="note">${reg.desc}</div><div class="bits">${cells}</div>${extra}`;
}

function renderInterp() {
  uiPaint("interp", document.getElementById("interp"), (D.interpretation || [])
    .map(l => `<div style="margin:2px 0">• ${esc(l)}</div>`).join("") || "No notes for this scan.");
}
function renderDmesg() {
  const hl = l => /GFW|GfwBoot|RmInitAdapter|failed|ERROR/i.test(l);
  uiPaint("dmesg", document.getElementById("dmesg"), (D.dmesg_tail || "")
    .split("\n").map(l => hl(l) ? `<span class="hl">${esc(l)}</span>` : esc(l)).join("\n"));
}
function renderHex() {
  const t = document.getElementById("hextable");
  const draw = q => {
    const hex = D.hexnonzero || [];
    const vis = hex.filter(([o, v]) => !q || (fmt(o) + " " + fmt(v)).toLowerCase().includes(q));
    let html = "<table><tr><th>offset</th><th>value</th><th>bits</th></tr>";
    for (const [o, v] of vis.slice(0, 600))
      html += `<tr><td class="mono">0x${o.toString(16).toUpperCase().padStart(6, "0")}</td>` +
        `<td class="mono">${fmt(v)}</td><td class="mono note">{${bitsOf(v).join(",")}}</td></tr>`;
    uiPaint("hextable", t, html + "</table>" +
      (vis.length > 600 ? `<div class="note" style="padding:6px">showing first 600 of ${vis.length}</div>` : ""));
  };
  draw("");
  document.getElementById("hexsearch").oninput = e => draw(e.target.value.trim().toLowerCase());
}

function renderLive() {  // cheap: everything except rows/dmesg/hex/interp
  renderMeta(); renderStatus(); renderVerdict(); renderTopo(); renderTpc();
  renderProposedBurns();
  renderShadow();
}
function renderAll() {
  renderLive(); renderRows(); renderInterp(); renderDmesg(); renderHex();
}

// ---- task-48 render-on-change: an idle DOM is a quiet DOM ----------------
// Rule: every periodic renderer computes the EXACT string its face would
// show and commits it ONLY when it differs from what is already painted.
// For innerHTML the signature IS the rendered string (cached per output
// slot); for textContent/className/display/disabled/title the live DOM
// value is the signature (a string compare against it is exact). A user
// interaction that mutates state changes the rendered string, so the
// change still paints on the same call — skipping can never go stale.
// uiBump() clears every html-slot signature (mode switch re-homes nodes);
// the existing `G.sig = ""` idiom remains the guide's fast-path bypass.
const UI_HTML = Object.create(null);   // slot key -> last painted innerHTML
function uiPaint(slot, el, html) {     // guarded innerHTML; true = painted
  if (!el) return false;
  if (UI_HTML[slot] === html) return false;
  UI_HTML[slot] = html;
  el.innerHTML = html;
  return true;
}
function uiText(el, txt) {             // guarded textContent
  if (el && el.textContent !== txt) el.textContent = txt;
}
function uiCls(el, c) {                // guarded className
  if (el && el.className !== c) el.className = c;
}
function uiDisp(el, v) {               // guarded style.display
  if (el && el.style.display !== v) el.style.display = v;
}
function uiAttr(el, n, v) {            // guarded setAttribute
  if (el && el.getAttribute(n) !== v) el.setAttribute(n, v);
}
function uiDis(el, d) {                // guarded disabled
  if (el && el.disabled !== !!d) el.disabled = !!d;
}
function uiBump() {                    // central invalidator (node re-home)
  for (const k of Object.keys(UI_HTML)) delete UI_HTML[k];
  G.sig = "";
}
// UX state across a rebuild that DID happen: focus (+ caret/selection) and
// the window scroll offset. Snapshot before the commit, restore after.
function uiSnap() {
  try {
    const a = document.activeElement;
    const f = (a && a !== document.body && a.id)
      ? { id: a.id,
          s: (typeof a.selectionStart === "number") ? a.selectionStart : null,
          e: (typeof a.selectionEnd === "number") ? a.selectionEnd : null }
      : null;
    const hs = document.getElementById("hunt-shots");
    return { f, hs: hs && [hs.scrollTop, hs.scrollLeft], y: Math.round(window.scrollY ||
             (document.documentElement && document.documentElement.scrollTop) || 0) };
  } catch (e) { return null; }
}
function uiRestore(snap) {
  if (!snap) return;
  try {
    const hs = snap.hs && document.getElementById("hunt-shots");
    if (hs) { hs.scrollTop = snap.hs[0]; hs.scrollLeft = snap.hs[1]; }
    if (snap.f) {
      const el = document.getElementById(snap.f.id);
      if (el) {
        try { el.focus({ preventScroll: true }); } catch (e) { el.focus(); }
        if (snap.f.s != null && el.setSelectionRange) {
          try { el.setSelectionRange(snap.f.s, snap.f.e); } catch (e) {}
        }
      }
    }
    if (Math.round(window.scrollY || 0) !== snap.y) window.scrollTo(0, snap.y);
  } catch (e) {}
}

// ---------------------------------------------------------------- tabs
function switchTab(name) {
  document.querySelectorAll(".tab").forEach(b => {
    const on = b.dataset.tab === name;
    b.classList.toggle("on", on);
    b.setAttribute("aria-selected", on ? "true" : "false");  // B13
    b.tabIndex = on ? 0 : -1;                                // B13: roving tab stop
  });
  document.querySelectorAll(".tabpane").forEach(p =>
    p.classList.toggle("on", p.id === "tab-" + name));
  try { history.replaceState(null, "", "#" + name); } catch (e) {}
  if (window.__onTabChange) window.__onTabChange(name);
}
document.querySelectorAll(".tab").forEach(b =>
  b.onclick = () => switchTab(b.dataset.tab));
// B13: ArrowLeft/Right (plus Home/End) move focus and activation on the tablist.
document.querySelector(".tabs").addEventListener("keydown", e => {
  const tabs = [...document.querySelectorAll(".tab")];
  const i = tabs.indexOf(document.activeElement);
  if (i < 0) return;
  let j = null;
  if (e.key === "ArrowRight") j = (i + 1) % tabs.length;
  else if (e.key === "ArrowLeft") j = (i - 1 + tabs.length) % tabs.length;
  else if (e.key === "Home") j = 0;
  else if (e.key === "End") j = tabs.length - 1;
  if (j === null) return;
  e.preventDefault();
  tabs[j].focus();
  switchTab(tabs[j].dataset.tab);
});

// ------------------------------------------------- P1 mode shell (Simple/Advanced)
// One body class is the switch (CSS owns visibility — see the mode CSS near
// .tabpane); the Advanced DOM is hidden, never removed, so every existing
// handler and poller keeps running. Persistence mirrors the other per-browser
// ga100.* localStorage keys; absent key => simple + first-visit chooser.
const MODE_KEY = "ga100.mode";
function applyMode(mode) {
  const simple = mode !== "advanced";  // anything but "advanced" is simple
  // task 48: a mode switch re-homes shared nodes (strip, step-1 natives,
  // burn trigger) — every cached paint signature is stale from here on.
  uiBump();
  document.body.classList.toggle("mode-simple", simple);
  document.body.classList.toggle("mode-advanced", !simple);
  document.getElementById("modeseg-simple").classList.toggle("on", simple);
  document.getElementById("modeseg-advanced").classList.toggle("on", !simple);
  document.getElementById("modeseg-simple").setAttribute("aria-pressed", simple ? "true" : "false");
  document.getElementById("modeseg-advanced").setAttribute("aria-pressed", simple ? "false" : "true");
  // P2 hook: let the guide re-home the strip / native controls on EVERY mode
  // application (boot included). The guide block defines __guideSync earlier
  // in this script than any applyMode caller; the guard covers the static
  // (live=False) page where the guide block never runs.
  if (window.__guideSync) window.__guideSync(simple);
  // 227d F24: the top-bar version pill is mode-aware — re-render it on
  // every mode application (guarded: defined later in this script).
  if (window.__updRender) window.__updRender();
}
function setMode(mode) {
  localStorage.setItem(MODE_KEY, mode);
  applyMode(mode);
  // land the user on what just became visible (no reload — plain DOM)
  if (mode === "advanced") {
    const on = document.querySelector(".tab.on") || document.querySelector(".tab");
    if (on) on.focus();
  } else {
    const g = document.getElementById("guide-head");
    if (g) g.focus();
  }
}
document.getElementById("modeseg-simple").onclick = () => setMode("simple");
document.getElementById("modeseg-advanced").onclick = () => setMode("advanced");
function openModeChooser() { document.getElementById("modebg").classList.add("open"); }
function closeModeChooser() { document.getElementById("modebg").classList.remove("open"); }
function chooseMode(mode) {          // first-visit: choose once, never re-ask
  setMode(mode);
  closeModeChooser();
}
document.getElementById("modechoice-simple").onclick = () => chooseMode("simple");
document.getElementById("modechoice-advanced").onclick = () => chooseMode("advanced");

// ================================================== P2 simple-mode guide
// GUIDE — the step registry, and the interface contract for P3/P4:
//   one object per step: {id:"s1".."s6", title,
//     derive(state) -> "done" | "current" | "locked" | "inprogress",
//     result?(state) -> collapsed one-line face when done,
//     render(el, state) -> fills the step body for current/inprogress/locked}
//   state = guideState(): a snapshot rebuilt at every render from data the
//   page already polls (global D fed by /api/live + /api/full, plus GETs of
//   /api/gpus + /api/driver + /api/glitch/status — no invented endpoints,
//   NO stored step state: every reload re-derives, spec §3).
//   renderGuide(state) rebuilds #gsteps: completed = collapsed one-liner,
//   current = expanded card, future = dimmed title-only. Later phases
//   replace the s3–s6 stubs (marked P3/P4) without touching this framework.
const G = { driver: null, campaign: null, busy: false, blacklistOn: true,
            opLog: null, sig: "",
            // P3 state — all derived per render or fetched fresh; the only
            // persisted piece is the picker SELECTION (ga100.guideSel),
            // never the step (spec §3 derivation rule).
            sel: null, inv: null, invErr: null, invBusy: false, invTried: false,
            plan: null, planErr: null, lastTog: null, planT: 0,
            // task 226 F2: true only between an intent-issued schedulePlan
            // and its reply — the budget face says "Planning…" ONLY while
            // a request is genuinely in flight, never as a page-presence
            // default.
            planPending: false,
            // task 51: cached read of the EXISTING GET /api/ff/layout —
            // zone numbers for the burn-space faces; layoutT = single
            // in-flight guard. Nothing new is persisted.
            layout: null, layoutT: 0,
            // P42: presetAnim = per-render flip set for the card flash
            // (cleared after one animation cycle); presetAnimT its timer.
            presetAnim: null, presetAnimT: 0,
            // task 209: presetNote = one-line note set when the Full
            // preset dropped devid on a consent decline (rendered while
            // the selection actually lacks devid; cleared on the next
            // preset apply). Nothing new is persisted.
            presetNote: "",
            checkRes: null, huntErr: null, huntDoneNote: null, armRes: null,
            busyHunt: false, busyBurn: false, busyCheck: false,
            planBusy: false, checkAt: 0, checkFresh: 0,
            // P5 hygiene: planSeq = per-request sequence for the
            // response-ordering drop (see refreshPlan). planBusyStreak is
            // DEAD SINCE 226: the 5 s -> 30 s busy backoff chain it
            // counted was removed with the passive-retry trigger (226 F2);
            // the writers below stay only to keep the state shape stable.
            planBusyStreak: 0, planSeq: 0,
            // task 222: true while the scheduler is paused because the
            // view shows a saved dump (see refreshPlan).
            planPaused: false,
            // v2 review: stalePlan = selection changed while the picker owned
            // checked queue entries (burngate stays disabled until a fresh
            // Check rebuilds the queue); invTries/invGiveUp = bounded
            // busy-retry.
            stalePlan: false, invTries: 0, invGiveUp: false,
            tally: null, burnN0: 0, gpus: null,
            // P4 step-6 sources — every one is a FRESH server read, never a
            // stored step (§2.3 derivation rule): journal events, cold-cycle
            // verdict, HBM report, and the mock reboot refusal note captured
            // from the real POST response. planInit is a LEGACY HARNESS PROP
            // since 226: the once-per-load budget trigger it gated is gone
            // (planning rides user intent only); p61's write is a no-op.
            hist: null, histMine: null, histMineExact: false,
            reboot: null, hbm: null, hbmTried: false,
            rebootNote: null, rebootRaw: null, planInit: false,
            // P4b consented A100 stage — lazy-init via a100(): the consent
            // SWITCH persists (user intent, like ga100.guideSel); the typed
            // sentence and every verdict are per-session / server reads.
            a100: null };
async function gget(u) {
  try { const r = await fetch(u, {cache: "no-store"}); return await r.json(); }
  catch (e) { return null; }
}
function guideState() {
  const el = id => document.getElementById(id);
  const vis = e => !!e && e.style.display !== "none";
  return {
    totals: (D.tpc && D.tpc.totals && D.tpc.totals.have_data)
              ? D.tpc.totals : computeTpc().totals,   // same extraction as the dump render
    rows: D.row_count || 0, serial: D.serial || null, bdf: D.bdf || null,
    started: D.started || null,
    running: !!(G.campaign && G.campaign.running),
    driver: G.driver, busy: G.busy,
    noCard: vis(el("cardless")), paused: vis(el("boundbar")),
    saved: vis(el("dumpsrc")),
    liveMsg: el("liveind") ? el("liveind").textContent : "",
    interp: (D.interpretation || []).slice(-1)[0] || "",
    // P3 derivations — all from live server state + the reused advanced
    // machinery (bridges); nothing is stored step state.
    queueN: (window.__guideQueueState ? window.__guideQueueState().n : 0),
    queueChecked: (window.__guideQueueState ? window.__guideQueueState().checked : false),
    winText: (window.__guideWindowState ? window.__guideWindowState() : "burn window: n/a"),
    winOpen: !!(G.campaign && (G.campaign.window_held ||
               (G.campaign.stats && G.campaign.stats.goldilocks))) ||
             (function () { const g = (G.gpus || []).find(x => x.bdf === (D.bdf || "")) || (G.gpus || [])[0]; return !!(g && g.goldilocks); })(),
    burnRunning: !!(G.campaign && G.campaign.running && G.campaign.params &&
                    G.campaign.params.mode === "burn"),
    attempts: (G.campaign && G.campaign.stats && G.campaign.stats.attempts) || 0,
    busyHunt: G.busyHunt, busyCheck: G.busyCheck,
  };
}
function glq(entry, what) {   // inline ?-link: color-only, underline on hover
  return ` <a class="glink glq" href="#" data-gl="${entry}" title="${what}" aria-label="${what}">?</a>`;
}
function techRaw(text) {     // raw server text always available, always collapsed
  return `<details class="note"><summary>Technical details</summary>` +
    `<pre class="mono" style="white-space:pre-wrap;margin:6px 0 0">${esc(text)}</pre></details>`;
}

// ---- status strip (§2.5): RE-PARENT the real nodes, never copy them ----
// #livebar (live pill #liveind + #gpusel, kept correct by the original
// populateGpuSel incl. its ghost-BDF fix) and the real burn-window pill
// #bq-window (kept live by the existing pollWindow) move into #gstrip in
// Simple mode and back on mode switch; page-poll + full-dump controls
// belong to step 1 in Simple mode.
const GDUMP = document.getElementById("fulldump");
const GPOLL = document.getElementById("pollsel")
  ? document.getElementById("pollsel").parentElement : null;
const STRIP_ORIG = new Map();
function mountStrip(simple) {
  const strip = document.getElementById("gstrip");
  if (!strip) return;
  const els = [document.getElementById("livebar"),
               document.getElementById("bq-window")].filter(Boolean);
  for (const el of els)
    if (!STRIP_ORIG.has(el)) STRIP_ORIG.set(el, {p: el.parentElement, n: el.nextSibling});
  for (const el of els) {
    const o = STRIP_ORIG.get(el);
    if (simple) {
      const host = el.id === "bq-window" ? document.getElementById("gstrip2") : strip;
      const ref = el.id === "bq-window" ? document.getElementById("ginterp")
                                         : document.getElementById("gstrip2");
      if (host && el.parentElement !== host) host.insertBefore(el, ref);
    } else if (o.p && el.parentElement !== o.p) {
      o.p.insertBefore(el, (o.n && o.n.parentElement === o.p) ? o.n : null);
    }
  }
}
function g1native() {   // page-poll + full-dump controls into step 1's card
  const host = document.getElementById("g1n");
  if (!host) return;
  if (GPOLL && GPOLL.parentElement !== host) host.appendChild(GPOLL);
  if (GDUMP && GDUMP.parentElement !== host) host.appendChild(GDUMP);
}
function g1restore() {  // back into the livebar flexline, original order
  const bar = document.getElementById("livebar");
  if (!bar) return;
  const line = bar.querySelector(".flexline");
  if (!line) return;
  const note = line.querySelector(".note");
  if (GPOLL && GPOLL.parentElement !== line) line.insertBefore(GPOLL, note);
  if (GDUMP && GDUMP.parentElement !== line) line.insertBefore(GDUMP, note);
}

// ---- step 2 driver op (spec §3 Step 2) ----
async function guideDriverOp() {
  if (G.busy) return;
  G.busy = true; G.opLog = null; G.sig = ""; renderGuide();
  const op = async o => {
    try {
      const r = await fetch("/api/driver/op",
        {method: "POST", headers: {"Content-Type": "application/json"},
         body: JSON.stringify({op: o, confirm: true})});
      return await r.json();
    } catch (e) { return {error: String(e)}; }
  };
  const out = [["unload", await drvUnload()]];
  if (G.blacklistOn && !out[0][1].error) out.push(["blacklist", await op("blacklist")]);
  G.opLog = out; G.busy = false;
  G.driver = await gget("/api/driver");
  G.sig = ""; renderGuide();
}
function g2opBlock() {
  if (!G.opLog) return "";
  const mock = G.opLog.some(([, r]) => r && r.error &&
    /not available in mock mode/.test(String(r.error)));
  const okAll = G.opLog.every(([, r]) => r && !r.error);
  const raw = G.opLog.map(([op, r]) =>
    op + ": " + (typeof r === "string" ? r : JSON.stringify(r, null, 1))).join("\n");
  const line = mock
    ? `<b class="warn">This is a demo (mock) console — driver changes are real-hardware only.</b>`
    : okAll
      ? `<b class="ok">Driver op finished — the state above refreshed.</b>`
      : `<b class="warn">The driver change did not finish. The details below say why.</b>`;
  return `<div style="margin-top:8px">${line}${techRaw(raw)}</div>`;
}

// ============ P3: feature picker (step 3) + hunt/verify (step 4) + burn (step 5) ============
// Client pass-map (addendum §2.2) — derived, never server state; it
// mirrors the server's own _FF_PASS (service.py). Task 202 (owner: "the
// A100 DEVIDA and DEVIDB is not in the simple mode that i also want"):
// `devid` IS a picker card like every other feature — identity stage (3),
// composing into the Pass-1 session (task 205 ruling: all burns in Pass 1
// — one glitch attempt total); its tick rides the P4b consent ritual.
// `p2p` stays a card too (an owner reversal returned the trap-13 retarget
// to the list; the server's recipe guards decide whether a given card
// offers it).
const PASSMAP = {sms: 1, vram: 1, pcie: 1, nvlink: 2, mig: 2, nvdec: 2,
                 nvjpg: 2, ofa: 2, ecc: 2, opengl: 2, vgx: 2,
                 p2p: 2,   // retargets existing IFF rows — no append slots
                 devid: 3, // identity: asks for consent
                 ss_override: 1};   // main unlock (boot-instruction tuple)
const OPTIONAL_EXTRAS = ["p2p", "vgx", "opengl"];  // ticked by hand only — never in a preset
const COLSET = {ecc: 1, opengl: 1, vgx: 1};        // ordinary column OTP — no append rows
const REDSET = {sm_speed: 1, ecc: 1, opengl: 1, vgx: 1};
const RECOMMENDED = ["sms", "vram", "pcie", "ss_override"];  // main unlock
// task 217 (owner ruling): "if someone wants to unlock their gpu what
// would be the reason not having the feature that can be unlocked
// regardless if you need it" — the picker must not present N individual
// decisions for features that always ride together. The five shared-word
// engines ride the SAME topology words (all PASSMAP 2), so they collapse
// into ONE card: one tick maps onto all member keys in G.sel;
// guidePlanSel and the server plan stay UNCHANGED — the member keys
// remain the single source of truth, the collapsed card is presentation
// only. A blocked member never merges: it stays its own card so the
// server's verbatim refusal is unmissable.
const ENGINE_MEMBERS = ["nvdec", "nvjpg", "ofa", "mig", "nvlink"];
const ENGINE_CARD = "engines";
const ENGINE_LABEL = "Media & compute engines";
// addendum §5 — benefit sentences, table-checked wording, verbatim
// ---- task 150: plain-wording for simple-mode copy ----------------------
// The planner (ga100_ff.py) stays the verbatim fact source for Advanced
// panes; in SIMPLE mode these exact planner strings render through this
// copy map instead (owner directive: replace 149's jargon list with its
// fact-checked plain wording — every number and condition preserved).
const PLAIN150 = [
  [/^FF topology (\d+) -> (\d+) SMs \(includes RECONFIG\)\.?$/,
   m => "Core count set by the card's fuses: " + m[1] + " -> " + m[2] +
        " cores (counts the cores freed by the reconfiguration fuses too)."],
  [/^Counts use FF DISABLE and RECONFIG; runtime overrides can already expose more SMs\.?$/,
   "Counts come from the card's built-in off-switches and reconfiguration fuses; through runtime overrides the card can already show more cores."],
  [/^GPCs containing defective PES units remain disabled\.?$/,
   "Core groups that contain factory-defective processing units stay switched off."],
  [/^Partition unlock only; usable GiB depends on populated HBM, geometry and memory tests\.?$/,
   "Only the partition switch changes; how many GB you can actually use depends on which memory (HBM) is fitted, the memory geometry, and passing the memory tests."],
  [/^Gen3 mapping: chain 2 block 39 payload bit 9 \(chain position 633\); user-confirmed working\.?$/,
   "The Gen3 switch sits at fuse-array position chain 2 / block 39, bit 9 (overall position 633) — a user has confirmed this works."],
  [/^Clears speed restrictions; does not repair lanes, add PCB capacitors or train the link\.?$/,
   "Removes speed limits; it does not repair the link lanes, add PCB capacitors, or renegotiate (train) the link."],
  [/^24-bit native rate selectors (\S+) -> 0; OPT_SM_SPEED_SELECT_DP_CONTROL: 1 -> 0, two copies\.?$/,
   m => "The 24-bit speed fuses " + m[1] + " are cleared to zero, and the double-precision speed-control switch flips 1 -> 0 in both of its copies."],
  [/^Clears C2\/O78 and O79\[7:0\], preserving O79\[15:8\]; FP64 uses rows 6\/7 bit 27 undo\.?$/,
   "Clears the speed fields in C2/O78 and the lower half of O79, leaving O79[15:8] alone; the double-precision (FP64) restore uses rows 6/7 bit 27's undo bit."],
  [/^The eight-selector group is inferred from saved readouts; individual selector order is unresolved\.?$/,
   "The console works the eight speed switches out from the card's stored readings; their exact order isn't certain."],
  [/^Existing SS0\/SS1 IFF writes are preserved and ignored for native completion detection\.?$/,
   "Boot-instruction records already burned are left untouched and don't count toward proving the speed unlock finished."],
  [/^Inferred TOP_FS mapping: chain 1 bits (\d+)(?:\.\.(\d+))?; saved-readout\/layout checks passed, hardware unlock unverified\.?$/,
   m => "Location worked out from the card's stored readings (first chain, bits " +
        (m[2] ? m[1] + "-" + m[2] : m[1]) +
        "): checks against saved data passed, but a real unlock has never been verified on hardware."],
  [/^Releases hardware pipes; MIG mode\/profiles still need compatible driver\/firmware setup\.?$/,
   "Unlocks the hardware paths; running multi-instance (MIG) partitions still needs driver/firmware that supports it."],
  [/^Releases decoder engines; working decode still needs firmware and userspace video support\.?$/,
   "Unlocks the video decoders; video still needs the right firmware and PC-side video software."],
  [/^Native ECC \+ row remapping \+ poison \(column fuses\)\.?$/,
   "Hardware error-correction, automatic bad-memory-row repair, and bad-row marking — all set in permanent column fuses."],
  [/^SM instruction speed \(native FF \+ FP64 column\)$/,
   "Core instruction speed (full-rate fuses + double-precision (FP64) column)"],
  [/^Native poison requires post-ECO GA100 \(subrevision >= 1\)$/,
   "The bad-row marking scheme needs a GA100 of the newer silicon revision (subrevision 1 or later)."],
  [/^OPT_ROW_REMAPPER_EN: primary\/redundant mismatch(?:; possible partial burn, no retry)?$/,
   "Bad-row repair switch: the primary and redundant copies disagree; possible partial burn, no retry."],
  [/^(OPT_ECC_EN|OPT_ROW_REMAPPER_EN|OPT_SM_TTU_EN_CONTROL): (\d) -> (\d), two copies\.?$/,
   m => ({OPT_ECC_EN: "error-correction", OPT_ROW_REMAPPER_EN: "bad-row repair", OPT_SM_TTU_EN_CONTROL: "the SM_TTU control"}[m[1]] || m[1]) +
        " " + (m[2] === "0" && m[3] === "1" ? "on" : m[2] === "1" && m[3] === "0" ? "off" : m[2] + " -> " + m[3]) +
        " (and its redundant copy too)"],
  // task-172 (173 HIT-3): the new per-field refusal form must map through
  // the SAME plain names — an unmapped segment would leak the raw OPT_
  // name onto the simple face (OLD150 ban) and break the combined branch.
  // ([^;]+), NOT (.+): a greedy tail would also swallow the '; '-joined
  // sibling segments when plain150Segment sees the WHOLE combined summary
  // (the whole-string match short-circuits plain150 before its
  // 'Two switches flipped' combined branch — 172c debug). No refusal
  // reason contains '; ', so a segment still matches fully.
  [/^(OPT_ECC_EN|OPT_ROW_REMAPPER_EN|OPT_SM_TTU_EN_CONTROL): refused — ([^;]+)$/,
   m => ({OPT_ECC_EN: "error-correction", OPT_ROW_REMAPPER_EN: "bad-row repair", OPT_SM_TTU_EN_CONTROL: "the SM_TTU control"}[m[1]] || m[1]) +
        ": refused — " + m[2]],
  [/^Ordinary column OTP: consumes no FF\/IFF append slots; no legacy poison or ECC-undo writes\.?$/,
   "Normal one-time memory columns: no record slots are used, and no old-style bad-row or error-correction-undo records are written."],
  [/^ECC data and row remapping are set; post-ECO poison consumes SM_TTU's one-time undo\.?$/,
   "Error-correction and bad-row repair are enabled; the newer (post-ECO) bad-row marking scheme spends the one and only undo bit of the SM_TTU unit."],
  [/^No separate ECC-defect mask is known; prior testing does not establish every ECC domain's health\.?$/,
   "There is no known list of memory areas already faulty at the factory; earlier testing hasn't proven every area is healthy."],
  [/^Requires compatible firmware\/InfoROM and saved ECC policy; native initialization and containment need verification\.?$/,
   "Needs firmware and the card's own stored settings (InfoROM) that support it; how the card starts up and handles errors on its own isn't verified yet."],
  [/^Column programming and cold-boot enables verified on c2; correction\/containment still need functional validation\.?$/,
   "The column writes were verified to take effect after a full power-off (cold) restart on the c2 trial (2026-11-15); actual error correction and containment still need functional testing."],
  [/^Reworks two existing IFF rows; consumes no append slots\.?$/,
   "Reuses two of the card's boot-instruction rows; no new slots used."],
  [/^Removes trap-13 FORCE_ERROR_RETURN; preserves its MATCH, MASK and MATCH_CFG writes\.?$/,
   "Drops the 'force error return' boot instruction and keeps its MATCH, MASK and MATCH_CFG setup writes intact."],
  [/^Header is programmed before data; interrupted\/unknown recipes are refused\.?$/,
   "Each record's header is written before its contents; anything interrupted or unrecognized is refused."],
  [/^Boot replay and functional peer access require hardware validation\.?$/,
   "Starting up cleanly, and cards working together, still need real-hardware testing."],
  // task 229 (F-1): the /api/inventory + /api/feature/sheet copy that
  // rides the SERVER payload (ga100_ff feature label/summary/notes) —
  // per-sentence entries (owner ruling: never a blind token swap that
  // breaks grammar; honesty classes preserved — 'already burned' stays
  // 'already burned', the guide-class honesty of every line is intact).
  [/^Boot-instruction records already burned \(SS0\/SS1\) are left untouched and don't count toward proving the speed unlock finished\.$/,
   "Boot-instruction records already burned are left untouched and don't count toward proving the speed unlock finished."],
  [/^P2P privileges \(retarget existing trap-13 IFF\)$/,
   "P2P privileges (retarget the existing error-forcing boot instruction)"],
  [/^Retarget trap-13 ACTION to NV_P2P_PRIV_LEVEL_MASK=0xffffffff$/,
   "Retarget the old error-forcing setup to NV_P2P_PRIV_LEVEL_MASK=0xffffffff"],
  [/^Drops the trap-13 'force error return' boot instruction and keeps its MATCH, MASK and MATCH_CFG setup writes intact\.$/,
   "Drops the old error-forcing setup's 'force error return' boot instruction and keeps its MATCH, MASK and MATCH_CFG setup writes intact."],
  [/^Permanent compute override: the two GPU2-verified boot-instruction writes \(SS0\/SS1\) that keep full speed after a restart$/,
   "Permanent compute override: the two GPU2-verified boot-instruction writes that keep full speed after a restart"],
  [/^Boot-instruction records already burned \(SS0\/SS1\) — the speed override is permanent; nothing left to propose$/,
   "Boot-instruction records already burned — the speed override is permanent; nothing left to propose"],
];
function plain150Segment(s) {
  const t = String(s == null ? "" : s);
  for (const [re, out] of PLAIN150) {
    const m = t.match(re);
    if (m) return typeof out === "function" ? out(m) : out;
  }
  return null;
}
function plain150(s) {
  if (typeof s !== "string" || !s) return s;
  const whole = plain150Segment(s);
  if (whole !== null) return whole;
  // dynamic planner form: 'RECONFIG restrictions to clear: GPC3 TPCs: 0; GPC5 TPCs: 0'
  const rc = s.match(/^RECONFIG restrictions to clear: (.+?)\.?$/);
  if (rc && /GPC\d+ TPCs?/.test(rc[1])) {
    const parts = rc[1].split(";").map(p => p.trim()).filter(Boolean).map(p => {
      const g = p.match(/^GPC(\d+) TPCs?:\s*([\d,\s]+)$/);
      return g ? "core-group " + g[1] + " keeps core-pair (TPC) " +
                 g[2].trim().replace(/\s*,\s*/g, ", ") + " switched off" : p;
    });
    return "Extra fuse locks still to release: " + parts.join("; ") +
           " (2 cores per core-pair).";
  }
  // ecc-style combined summary: 'A: 0 -> 1, two copies; B: ...; C: ...'
  if (/two copies/.test(s)) {
    const segs = s.split("; ").map(plain150Segment);
    if (segs.length > 1 && segs.every(x => x !== null)) {
      // task-172 (173 HIT-3): the count word DERIVES from the segments
      // that actually flip — a refused segment never inflates it (a
      // 2-of-3 card must read 'Two', never 'Three'). t150b's three-
      // segment fixture still prints the byte-identical 'Three switches
      // flipped …' line.
      const WORDS172 = ["No", "One", "Two", "Three", "Four", "Five"];
      const flipped = segs.filter(x => !/: refused — /.test(x));
      const refused = segs.filter(x => /: refused — /.test(x));
      const w = WORDS172[flipped.length] || String(flipped.length);
      return w + (flipped.length === 1 ? " switch " : " switches ") +
             "flipped (each in both copies): " +
             flipped.map(x => x.replace(" (and its redundant copy too)", "")).join(", ") +
             (refused.length ? "; " + refused.join("; ") : "") + ".";
    }
  }
  return s;
}
// joined planner reasons ('A; B; C'): map every segment, keep unknowns verbatim
function plain150All(s) {
  if (typeof s !== "string" || !s) return s;
  const one = plain150(s);
  if (one !== s) return one;
  if (s.includes("; ")) {
    const segs = s.split("; ");
    const mapped = segs.map(x => { const p = plain150(x); return p === null ? x : p; });
    if (mapped.some((x, i) => x !== segs[i])) return mapped.join("; ");
  }
  return s;
}
// task 229 (F-1): fail-closed last line for SERVER payload copy. Every
// simple-face/sheet injection site of a server string (card label, state
// line, notes, defects, sheet title, Technical detail, Evidence lines)
// passes through here: the per-sentence PLAIN150 map first, then — if a
// retired machine token STILL survives (a future ga100_ff copy change
// with no entry yet) — a token-level scrub keeps the jargon off the
// simple face instead of leaking it. The per-sentence entries above stay
// the primary path; the scrub only catches what they miss. Verbatim
// fail-closed refusals (f.blocked) NEVER pass through here — they stay
// word-for-word by law (p46 B2).
const RETIRED_SCRUB = [
  [/\bSS0\/SS1\b/g, "boot-instruction records already burned"],
  [/\btrap-13\b/g, "the old error-forcing setup"],
  [/\[p2p\]/g, "P2P"],
];
function plain150Scrub(s) {
  const m = plain150All(s);
  if (typeof m !== "string" || !m) return m;
  if (!/SS0\/SS1|trap-13|\[p2p\]/.test(m)) return m;
  return RETIRED_SCRUB.reduce((x, [re, out]) => x.replace(re, out), m);
}
const GCOPY = {
  sms: "Run more processor cores: turns back on the compute cores the factory switched off, up to this card's own tested ceiling.",
  vram: "Make more memory partitions usable: re-enables the memory (HBM) groups the factory switched off.",
  pcie: "Lift the factory link-speed caps so the card can run at Gen3/Gen4.",
  devid: "Makes systems see the card as an A100. Burns both device IDs; you then need the matching A100 VBIOS.",
  nvlink: "Frees the fuse that keeps the NVLink ports off.",
  mig: "Frees the hardware pipes MIG partitions run on.",
  nvdec: "Frees the dedicated video-decoder engines.",
  nvjpg: "Frees the dedicated JPEG decoder.",
  ofa: "Frees the optical-flow accelerator.",
  sm_speed: "Clears the speed-limit fuses. Not needed if the compute override is burned, because that already lifts the limit.",
  ecc: "Finds and fixes memory errors, and swaps out bad memory rows.",
  opengl: "Unproven. The guide's own tool recommends leaving it off on this card.",
  vgx: "Only needed to share the card between virtual machines with NVIDIA's vGPU software.",
  p2p: "Lets two or more cards send data straight to each other. Needs at least two cards and a driver that supports it.",
  // task 217: the collapsed engines card's benefit line (verbatim owner
  // brief) — ONE decision for the five shared-word engines. The
  // per-engine GCOPY lines stay: every blocked/at-target engine keeps
  // its own card (and sheet) with its own benefit copy.
  engines: "Turns on the video decoder, JPEG, optical flow, MIG and NVLink together.",
  // task 182 (177 §4 lede, 185 CORRECTED WRITER TEXT): verbatim — the
  // sheet's plain line AND the picker card's benefit copy are this one
  // line (dsWhatLead falls back to GCOPY); jargon-free per the task-146
  // lede rule. NOT the brief's "speed unlock"/"replaced BIOS" wording.
  // No trailing period: 185 pins the line EXACTLY as 177 §4 has it.
  ss_override: "Makes the speed override permanent so an A100 BIOS keeps full speed after restart",
};
// picker card titles and grouping (labels stay in Details)
const GTITLE = {sms: "Compute cores", vram: "Memory", pcie: "PCIe speed", ss_override: "Compute override", nvlink: "NVLink", mig: "MIG",
                nvdec: "Video decode", nvjpg: "JPEG decode", ofa: "Optical flow", ecc: "ECC memory",
                opengl: "OpenGL", devid: "A100 device ID", p2p: "P2P between cards", vgx: "vGPU"};
const GCARD_GROUPS = [
  {id: "main", title: "Main unlock", blurb: "The cores, memory and speed. Start here.",
   names: RECOMMENDED},
  {id: "full", title: "Also in Full unlock", blurb: "Extra features the Full unlock button adds.",
   names: ["nvdec","nvjpg","ofa","mig","nvlink","ecc"]},
  {id: "identity", title: "A100 identity", blurb: "",
   names: ["devid"]},
  {id: "extras", title: "Optional extras", blurb: "Most people do not need these. They are never ticked for you.",
   names: OPTIONAL_EXTRAS, fold: true}];
const COST_YELLOW = "Permanent. Unlocks the hardware; using it may still need driver or firmware support.";
const COST_RED = "Permanent. Tested on fewer cards than the main unlock.";
// task 202/205: the identity stage (devid/ss_override) card cost line —
// the owner ruling recommends ONE Pass-1 session (one glitch attempt
// total); DEVIDB's match is mandatory, its timing flexible.
const IDENTITY_COST = "Permanent. Burns in the same session as the rest. It must match the A100 VBIOS you flash.";
G.sel = guideSelLoad();   // after the consts above (TDZ): default = main unlock
// P5 hygiene: restore the burn marker from sessionStorage (ga100.* namespace
// — cleared when the tab closes, so a fresh tab starts marker-less). The
// marker only feeds guideBurnVerified's ATTRIBUTION; the s5 done-face still
// requires the server's finished burn campaign with VERIFY-OK records — a
// restored marker alone can never show done.
try { G.burnN0 = parseInt(sessionStorage.getItem("ga100.burnN0") || "0", 10) || 0; }
catch (e) {}

function guideSelLoad() {   // selection ONLY persists (ga100.guideSel)
  try {
    const s = JSON.parse(localStorage.getItem("ga100.guideSel") || "null");
    if (Array.isArray(s)) {
      const kept = s.filter(n => PASSMAP[n]);
      // task 221c (owner ruling): p2p is strictly opt-in — consent is a
      // FRESH-SESSION tick + acknowledge popup; a RESTORE is not consent.
      // A p2p persisted in the pre-2218 era (ticking was then an explicit
      // no-op) would otherwise resurrect as a live selected burn now that
      // ticks compose (46ca290), with no warning — the popup is a tick-
      // event handler, restore is not one. Drop it from the restored
      // selection and re-save the cleaned array so the stale entry is gone
      // permanently after one load; every other feature persists exactly
      // as before.
      let clean = kept.filter(n => n !== "p2p");
      // older presets ticked vgx (before version 2) and opengl (before
      // version 3) for everyone: clear them once, so only a tick made by
      // hand from now on is kept
      const ver = localStorage.getItem("ga100.guideSelV");
      if (ver !== "3") {
        clean = clean.filter(n => ver === "2" ? n !== "opengl" : !OPTIONAL_EXTRAS.includes(n));
        try { localStorage.setItem("ga100.guideSelV", "3"); } catch (e2) {}
      }
      if (clean.length !== s.length) {
        try { localStorage.setItem("ga100.guideSel", JSON.stringify(clean)); }
        catch (e2) {}
      }
      return clean;
    }
  } catch (e) {}
  return RECOMMENDED.slice();
}
function guideSelSave() {
  try { localStorage.setItem("ga100.guideSel", JSON.stringify(G.sel)); }
  catch (e) {}
}
// task 217 (owner ruling): "if someone wants to unlock their gpu what
// would be the reason not having the feature that can be unlocked
// regardless if you need it" — FIRST-VISIT DEFAULT = every available
// feature ticked; the Full preset is then simply the default. Two
// exceptions, both rules unchanged: devid stays OUT until the identity
// consent exists (task 209 popup rules — never a silent identity
// inclusion), and a blocked feature is not 'available' by definition
// (its own card shows the server's verbatim reason). Applied
// programmatically at inventory arrival — NOT through a tick/preset
// path — so no consent/warning popup can fire on load; the popups stay
// exactly where the user ticks (guidePresetApply / the gcbox handler).
function guideDefaultSel() {
  // task-219 (owner: "it doesn't add a burn but its ticked ... why does it
  // exist?"): the default ticks every feature that ACTUALLY composes a burn.
  // task 218 (owner reversal of task-216): p2p DOES compose once ticked,
  // but it is NEVER pre-ticked — the owner keeps it strictly opt-in: the
  // first-visit default and the Full preset apply MINUS p2p, and the user
  // ticks the card by hand; every tick pops the warning (acknowledge =
  // "I want the burn", the card then burns like any other). Blocked cards
  // never join regardless.
  return invFeatures()
    .filter(f => f.status === "available")
    .map(f => f.name)
    .filter(n => PASSMAP[n] && !OPTIONAL_EXTRAS.includes(n) && (n !== "devid" || a100().on));
}
// P42 — Simple-mode preset chips (top of s4). A preset is a BULK SELECTION
// and nothing more: it writes G.sel through the exact path a checkbox edit
// uses (guideSelSave -> guideSelChanged -> schedulePlan), so the debounced
// POST /api/ff/plan, the budget line, the pass-split and every server guard
// in make_plan/check_queue stay the ONLY authority — wrapped, never
// duplicated. 'Recommended' restores the byte-identical RECOMMENDED default
// set; switching away from a hand-mixed selection DISCARDS the mix (document
// model: chips offer presets, the cards remain the fine-grained editor).
// 'Full unlock' selects every picker feature whose CURRENT /api/inventory
// status is available: blocked entries stay off+disabled with the server's
// verbatim reason, at-target entries are already unlocked and never join a
// selection (the same fail-early rule as the checkboxes). Task 209 (owner
// directive: "Yes it should popup for the full unlock"): the summary's
// burns-LAST claim is retired to the task-205 ruling — the identity change
// COMPOSES INTO THIS Pass-1 session and still burns behind its own typed
// consent (or the optional separate stage); the preset itself pops the
// existing identity consent when it would include the DEVID card
// (guidePresetApply). The `pre-firmware register write at boot · burns
// LAST` table line elsewhere is boot-stream FACT and stays.
const FULLPRESET_SUMMARY = "Burns everything in Main unlock and Full unlock, plus the A100 identity if you agree to it, in one session. Optional extras stay off unless you tick them.";
function guideFullSel() {
  // picker cards only — task 202: devid IS a card now (identity stage,
  // its tick rides the P4b consent ritual). task 218 (owner reversal of
  // task-216): p2p composes like any other burnable card once ticked,
  // but the FULL preset NEVER includes it — the owner ruling keeps p2p
  // opt-in: tick the card by hand and every tick pops the warning.
  // Blocked cards never join regardless.
  return invFeatures()
    .filter(f => f.status === "available")
    .map(f => f.name).filter(n => PASSMAP[n] && !OPTIONAL_EXTRAS.includes(n));
}
function guideRecommendedSel() {
  // ORCHESTRATOR DESIGN DECISION (task-43 close): the Recommended preset is
  // INVENTORY-DRIVEN — selection and display agree on the SAME derived set
  // A = {n in RECOMMENDED | invState(n) === "available"}. at-target features
  // are never selectable additions (M-1's fail-early rule, unchanged) but
  // are already satisfied, so they need no selection. No inventory yet ->
  // verbatim RECOMMENDED (byte-identical to the pre-M-1 no-inventory path).
  const rec = RECOMMENDED.slice();
  if (!invFeatures().length) return rec;
  return rec.filter(n => invState(n) === "available");
}
function guidePresetActive() {
  // derived, never stored: a chip is pressed while the selection IS its
  // derived set (Recommended = A above; Full = inventory-available picker
  // set) — comparing against the verbatim RECOMMENDED constant was the
  // M-1 collision bug 49 found (chip could not light while apply() lawfully
  // dropped the at-target member).
  const cur = G.sel.slice().sort().join(",");
  if (cur === guideRecommendedSel().sort().join(",")) return "recommended";
  const full = guideFullSel();
  return full.length && cur === full.slice().sort().join(",")
    ? "full" : "";
}
function guidePresetApply(k) {
  let want = k === "full" ? guideFullSel() : guideRecommendedSel();
  // M-1 (task-42 review, folded by task 43): a preset is a BULK SELECTION
  // and must ride the SAME fail-early rule as a checkbox click — belt-
  // braces for a stale render: nothing that does not CURRENTLY read
  // available can enter the selection (no direct G.sel bypass). Idempotent
  // on the derived set (guideRecommendedSel already filters); keeps the
  // no-inventory path byte-identical.
  if (invFeatures().length) want = want.filter(n => invState(n) === "available");
  // task 209 (owner directive: "Yes it should popup for the full unlock"):
  // the Full preset includes the DEVID identity card, so it rides the SAME
  // identity consent the card's own tick uses (task 202) — the EXISTING
  // confirm built from IDENTITY_CARD_CONSENT verbatim (no new facts, no
  // rewording). Accept grants the identical persisted flag the tick path
  // grants (ga100.a100.on) and proceeds with the full set; decline applies
  // the Full preset MINUS devid — every other card still applies, the
  // devid card stays unticked, and a one-line note (G.presetNote) says the
  // identity card was left out because consent was declined and can be
  // ticked individually. NEVER a silent devid. Already-consented hosts see
  // no second popup. Recommended never contains devid — untouched.
  G.presetNote = "";
  if (k === "full" && want.includes("devid") && !a100().on) {
    if (confirm(IDENTITY_CARD_CONSENT)) {
      const A0 = a100();
      A0.on = true; a100SwitchSave(true);
    } else {
      want = want.filter(n => n !== "devid");
      G.presetNote = "The DEVID identity card was left out of this " +
        "selection because identity consent was declined — you can tick " +
        "the card individually at any time.";
    }
  }
  // task 218 (owner reversal of task-216): the FULL preset NEVER includes
  // p2p — the card is opt-in by hand and the warning popup belongs ONLY to
  // the manual tick (never to the Full button, no popup on Full).
  // guideFullSel already filters p2p out; this is the belt-braces at the
  // compose point. A ticked p2p (manual tick + warning acknowledged)
  // composes like any other card — guidePlanSel no longer filters it.
  if (k === "full") want = want.filter(n => n !== "p2p");
  // visible diff: every card whose DISPLAYED tick FLIPS flashes once.
  // at-target cards display checked no matter the selection — never a flip.
  G.presetAnim = {};
  const flip = (n) => (G.sel.includes(n) || invState(n) === "at-target") !==
                      (want.includes(n) || invState(n) === "at-target");
  want.forEach(n => { if (flip(n)) G.presetAnim[n] = 1; });
  G.sel.forEach(n => { if (flip(n)) G.presetAnim[n] = 1; });
  G.sel = want;
  guideSelSave();            // persisted exactly like a checkbox edit
  G.lastTog = null; G.planErr = null;
  guideSelChanged();         // §7: selection change = queue edit
  schedulePlan();            // same debounce -> budget line via /api/ff/plan
  clearTimeout(G.presetAnimT);
  G.presetAnimT = setTimeout(() => { G.presetAnim = null; G.sig = "";
                                     renderGuide(); }, 1300);
  G.sig = ""; renderGuide();
}
async function gpost(u, body) {   // the read-only planner route needs POST
  try {
    const r = await fetch(u, {method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify(body)});
    return await r.json();
  } catch (e) { return {error: String(e)}; }
}
function invFeatures() { return (G.inv && G.inv.features) || []; }
function invState(n) { const f = invFeatures().find(x => x.name === n); return f ? f.status : null; }
function passPending() {
  // addendum §2.3: pass 2 is pending when the selected Pass-1 core is
  // already unlocked (inventory at-target) and a selected Pass-2 feature
  // is still available — the badge tells the user which pass they stand in.
  if (!G.sel.length || !invFeatures().length) return false;
  const p1 = G.sel.filter(n => PASSMAP[n] === 1);
  const p2 = G.sel.filter(n => PASSMAP[n] === 2);
  return p2.length > 0 && p1.length > 0 &&
         p1.every(n => invState(n) === "at-target") &&
         p2.some(n => invState(n) === "available");
}
function guidePlanSel() {
  return G.sel.slice();  // everything ticked composes in this session
}
function guidePlanBdf() {
  // v2 minor (d): the plan route resolves body.bdf exactly like check/start
  // use it — carry the SAME selected card so multi-card hosts cannot skew
  try { return window.__guideTargetBdf ? (window.__guideTargetBdf() || undefined) : undefined; }
  catch (e) { return undefined; }
}

// ============================================================ P4b — consented
// "Become an A100": the IDENTITY pass + the A100 SOFTWARE stage (addendum
// §2.3/§2.4, QUICKSTART Part 3). EVERY hop rides an already-shipped route —
// GET /api/rebrand/plan, the burnQueue -> /api/burn/check_queue -> typed
// BURN -> /api/burn/queue_start chain, /api/vbios/backup, /api/vbios/flash,
// /api/inforom/backup, /api/inforom/ecc, /api/driver/op, /api/system/reboot.
// No new endpoints, no client-side reimplementation of a server guard: the
// consent gates only disable affordances — the server stays the authority
// (rebrand_plan's own docstring: "This PLANS queue entries only — burning
// still goes through the queue").
const IDENTITY_SENTENCE = "I understand this changes the card's identity and " +
  "is permanent — there is no way back to the CMP 170HX device id.";
const IDENTITY_SUMMARY = "So far you have only added capability — the card " +
  "still reports itself as a CMP 170HX (device id 20c2). This stage " +
  "rewrites its PCI identity to A100 PCIe 80GB (10de:20b5) and hands it " +
  "matching software. This is the step where the card stops being a 170HX.";
const IDENTITY_PREREQ = "Honest prerequisites: the conversion needs a signed " +
  "A100 VBIOS and an InfoROM patch right after; the host must support " +
  "128 GiB 64-bit BAR / ReBAR.";
const IDENTITY_OPTOUT = "Your card keeps its 170HX identity — you can do " +
  "this any time later.";
// burned-DEVID won't-POST note (ALLSPARK wording, rev-23 §3) + the
// server's own VBIOS_POST_NOTE, byte-identical — both BEFORE consenting:
const IDENTITY_UNBOOT = "A burned A100 DEVID will not POST on the old CMP " +
  "VBIOS, so the card appears unbootable until you flash; this is expected, " +
  "not a brick.";
const VBIOS_ATTACH_NOTE = "After a VBIOS flash the card often needs a COLD " +
  "BOOT (PSU off) to attach — missing lspci/nvidia-smi output here is NOT " +
  "proof of failure.";
const IDENTITY_RULES = "What it burns: only the two DEVID identity records " +
  "from /api/rebrand/plan. Recommended: burn them with the main unlock — one " +
  "session, one glitch attempt total; this stage is the optional separate " +
  "pass, with its own Check the plan and its own typed BURN (a pass never " +
  "inherits a previous pass's consent). Effects need a COLD BOOT (PSU off).";
// task 202: the devid picker card's tick confirmation — the P4b identity
// consent built from the SAME verbatim constants the Become-an-A100
// stage renders (no new facts). Accepting grants the identical persisted
// consent flag the stage's switch uses (ga100.a100.on); the stage's own
// typed sentence + typed BURN gates stay exactly as strong as before.
const IDENTITY_CARD_CONSENT = IDENTITY_SUMMARY + " " + IDENTITY_UNBOOT +
  " Ticking the DEVID card grants this consent — the same switch as the " +
  "Become-an-A100 stage. The burn itself keeps its own typed gate.";
// sku 80 identity words (rev-23 §1): chain 2, blocks 37/38,
// data = devid<<1 = 0x416A -> 0x416A0942 / 0x416A0982 (ground truth
// rev-44). ROWS are never client-side — the plan route picks them.
const IDENTITY_WORDS = [0x416A0942, 0x416A0982];
const A100_BACKUP_PROMISE = "A fresh backup is saved and verified first — " +
  "the flash REFUSES if that fails.";
// THE one honest next-release pointer (no fake verify-live panel renders):
const A100_POINTER = "Installing the NVIDIA driver. Install it the usual way for your " +
  "Linux system, then load it from the Drivers tab in Advanced.";
function a100SwitchLoad() {
  try { return !!(JSON.parse(localStorage.getItem("ga100.a100") || "{}").on); }
  catch (e) { return false; }
}
// task 218 (owner reversal of task-216, verbatim ruling: "the idea was that
// the card is not auto selected as part of the full unlock but if the user
// selects the popup warning appears and that means the user wants to go
// ahead with the burn and at that point it should be considered just like
// any other iff burn cards"). p2p is a burnable card like every other —
// but NEVER pre-ticked and never part of Full: the warning pops on EVERY
// manual tick (no persisted acknowledgement — a second tick after an untick
// pops it again); acknowledging means the user wants the burn and its 2
// retarget rows compose through the normal plan/check path. Declining
// reverts the tick. The task-216 localStorage ack helpers are deleted
// with this contract.
const P2P_WARNING =
  "P2P is experimental and permanent\n\n" +
  "It lets two or more of these cards send data straight to each other. " +
  "With only one card it gives you nothing. It also needs a driver that " +
  "supports P2P.\n\n" +
  "• This has not been proven on a real card yet, so yours could be the " +
  "first.\n" +
  "• It cannot be undone. It changes two of your card's startup " +
  "instructions, and if power is lost between the two, this console " +
  "cannot repair it and your card may not work properly.\n\n" +
  "If you still want it: burn the main unlock first, restart, and check " +
  "your card works. Then come back and add P2P. Keep the power steady " +
  "while it burns.\n\n" +
  "OK adds P2P to your burn plan. Nothing is burned until you type BURN " +
  "at the final step. Cancel leaves P2P out.";
function a100SwitchSave(on) {
  try { localStorage.setItem("ga100.a100", JSON.stringify({on: !!on})); }
  catch (e) {}
}
function a100() {
  if (!G.a100) G.a100 = {
    on: a100SwitchLoad(), typed: false, plan: null, planErr: null,
    planBusy: false, added: 0, note: "", checkBusy: false, checked: null,
    skip: false,
    sw: {busy: "", vb: null, ifr: null, unload: null, vbRes: null,
         eccDry: null, ecc: null, s1Skip: false, s2Skip: false,
         s3Skip: false},
  };
  return G.a100;
}
function identityQueuedCount() {
  return window.__guideIdentityQueueState ? window.__guideIdentityQueueState() : 0;
}
function identityLanded() {
  // pure derivation (§2.3): the server's OWN proof the DEVID pair burned —
  // serial-attributed journal records, or last-wins presence in the card's
  // current dump. Never a stored step.
  const mine = guideHistMine();
  if (IDENTITY_WORDS.every(w => mine.some(e => ((e && e.word) >>> 0) === w)))
    return "journal";
  const st = IDENTITY_WORDS.map(w => lastWinsStatus(w));
  if (st.every(x => x && x.state === "present")) return "dump";
  return null;
}
function guideRoadSettled(s) {
  // step-6 reached state (§2.3 coldN source): the SAME server source that
  // makes step 6 current (journal or a session-verified burn), no pass
  // pending/running, and no capability record still queued. This gate
  // governs ONLY the separate identity-pass route (task 205 keeps the s7
  // stage as the optional second pass): a queue composed with the Pass-1
  // core is still mid-session, so the stage waits; once the composed
  // session verifies, the queue drains and the stage reads done.
  if (s.running || s.burnRunning || passPending()) return false;
  if (!(guideHistMine().length || guideBurnVerified(s))) return false;
  if (s.queueN > identityQueuedCount()) return false;
  return true;
}
// task 207: the rows the CURRENT burn queue already occupies, as a
// `&taken=` query-string suffix for GET /api/rebrand/plan. The rebrand
// route only sees the LIVE dump, where queued-but-unburned rows still read
// blank — so an identity pair composed on top of a filled session queue
// would land on rows the queue already claimed (the duplicate-row
// collision the owner hit). Passing the queue's rows makes the server step
// over them. Empty queue -> empty string -> the server's legacy blind scan,
// byte-identical. Used by the s7 guide stage.
function burnQueueTakenRows() {
  const rows = new Set();
  const add = (r) => { r = +r; if (Number.isInteger(r) && r >= 0) rows.add(r); };
  let asg = null;
  try { asg = window.__assignRows ? window.__assignRows(burnQueue) : null; }
  catch (e) { asg = null; }
  if (asg && Array.isArray(asg.rows)) {
    // the REAL allocator the check payload uses — its rows ARE the queue's
    // footprint: explicit custom rows (feature picker / master plan / a
    // prior DEVID pair) plus the auto-assigned FF words and mirror partners.
    for (const a of asg.rows) {
      if (a && a.row !== undefined && a.row !== null) {
        add(a.row);
        if (a.mirror) add(a.row + 1);
      }
    }
  } else {
    // allocator not ready (FF layout not loaded yet) — fall back to the rows
    // the queue claims explicitly, so the plan still avoids known collisions.
    for (const q of burnQueue) {
      if (q.customRow !== undefined && q.customRow !== null) {
        add(q.customRow);
        if (q.mirror) add(q.customRow + 1);
      }
    }
  }
  return [...rows].sort((x, y) => x - y);
}
function burnQueueTakenQs() {
  const rows = burnQueueTakenRows();
  return rows.length ? "&taken=" + rows.join(",") : "";
}
async function a100PlanLoad() {
  const A = a100();
  A.planBusy = true; A.planErr = null; G.sig = ""; renderGuide();
  const bdf = guidePlanBdf();
  // task 207: steer the pair off the rows the session queue already holds.
  const j = await gget("/api/rebrand/plan?sku=80" +
                       (bdf ? "&bdf=" + encodeURIComponent(bdf) : "") +
                       burnQueueTakenQs());
  if (!j) A.planErr = "rebrand plan fetch failed — no response";
  else if (j.error) A.planErr = j.error;      // the plan's refusal, verbatim
  else A.plan = j;
  A.planBusy = false; G.sig = ""; renderGuide();
}
function a100Add() {
  const A = a100();
  const recs = (A.plan.records || [])
    .map(r => ({word: r.value, label: r.label, row: r.row}));
  const r = window.__guideIdentityAdd
    ? window.__guideIdentityAdd(recs)
    : {error: "queue machinery unavailable — reload the page"};
  if (r.error) A.note = r.error;
  else if (r.dups) A.note = "DEVID pair already in queue (" +
    r.dups.join(", ") + ") — not added";
  else {
    A.added = r.added; A.note = "";
    G.armRes = null;   // a fresh pass starts with a clean verdict face
  }
  G.sig = ""; renderGuide();
}
async function a100CheckPlan() {
  const A = a100();
  if (A.checkBusy) return;
  A.checkBusy = true; G.sig = ""; renderGuide();
  const chk = window.__guideCheckQueue ? await window.__guideCheckQueue()
    : {error: "check machinery unavailable — reload the page"};
  A.checked = {check: chk, ok: !!(chk && chk.ok)};
  A.checkBusy = false; G.sig = ""; renderGuide();
}
// Live view of the flash tool, one for both modes: the server reads its output
// as it is printed.
const FLASH_SAY = {start: "Starting", backup: "Saving a backup", read: "Reading the card",
  clear: "Clearing the old image", write: "Writing the new image", verify: "Checking what was written",
  written: "Written", test: "Test run", ecc: "Adding the ECC setting", inforom: "Writing the InfoROM"};
const FLASH_JOB = {vbios: "Flashing the VBIOS", inforom: "Writing the InfoROM", ecc: "Turning on ECC", backup: "Saving a backup"};
const flashSec = x => (x < 10 ? x.toFixed(1) : Math.round(x)) + " s";
// the steps of a job in plain words; repeated ones are added up
function flashSteps(phases) {
  const out = []; let wrote = false;
  for (const p of phases || []) {
    if ((p.name === "start" || p.name === "written") && out.length) continue;
    const back = wrote && (p.name === "backup" || p.name === "read");
    const say = back ? "Reading it back" : FLASH_SAY[p.name] || p.name, last = out[out.length - 1];
    if (last && last.say === say) last.s += p.s || 0; else out.push({say, s: p.s || 0});
    if (["write", "inforom", "written"].includes(p.name)) wrote = true;
  }
  return out;
}
function flashList(steps, running) {
  return `<ol class="fsteps">` + steps.map((p, i) => {
    const now = running && i === steps.length - 1;
    return `<li class="${now ? "now" : "done"}"><span aria-hidden="true">${now ? "●" : "✓"}</span><span>${esc(p.say)}</span><span>${now ? "running" : flashSec(p.s)}</span></li>`;
  }).join("") + `</ol>`;
}
function flashTool(raw) {
  return raw ? `<details class="note"><summary>Output of the flash tool</summary><pre class="mono">${esc(raw)}</pre></details>` : ``;
}
function flashLiveHtml(j) {
  const ph = j.phases || [], pct = j.percent !== null && j.percent !== undefined ? j.percent : null;
  const test = ph.length > 0 && ph.every(p => p.name === "test"), steps = flashSteps(ph);
  return `<div class="flive"><div class="fhead"><b>${esc(test ? "Test run" : FLASH_JOB[j.op] || "Working on the card")}</b><span class="note">${pct !== null ? esc(pct) + "% · " : ""}${flashSec(j.elapsed_s || 0)}</span></div>` +
    `<progress max="100"${pct !== null ? ` value="${esc(pct)}"` : ``} aria-label="Flash progress"></progress>` +
    flashList(steps.length ? steps : [{say: "Starting", s: 0}], true) +
    `<div class="${test || j.op === "backup" ? "note" : "warn"}">${test || j.op === "backup" ? "Nothing is written to the card." : "Do not turn the computer off."}</div>` +
    flashTool(flashClean((j.lines || []).join("\n"))) + `</div>`;
}
// Only what changed is replaced: the progress bar keeps moving and an opened
// output stays open.
function flashPaint(el, h) {
  const t = document.createElement("template"); t.innerHTML = h;
  const old = el.firstElementChild, neu = t.content.firstElementChild;
  if (!old || old.children.length !== neu.children.length) { el.innerHTML = h; return; }
  [...neu.children].forEach((n, i) => {
    const o = old.children[i];
    if (o.outerHTML === n.outerHTML) return;
    if (n.tagName === "PROGRESS" && o.tagName === "PROGRESS") {
      if (n.hasAttribute("value")) o.value = Number(n.getAttribute("value")); else o.removeAttribute("value");
    } else if (n.tagName === "DETAILS" && o.tagName === "DETAILS") {
      const a = o.querySelector("pre"), b = n.querySelector("pre");
      if (a.textContent !== b.textContent) a.textContent = b.textContent;
    } else o.replaceWith(n);
  });
}
// nvflash redraws a text progress bar; the page has its own, so drop those.
// The other lines are its answer to an option this version does not have; the
// console then uses another one.
const FLASH_NOISE = /^(Command format not recognized|Press 'Enter' to list of the available commands|console read: Bad file descriptor|ERROR: Reading from the keyboard failed)/;
function flashClean(text) {
  return String(text || "").replace(/\[[=> ]*\]\s*\d{1,3}\s*%/g, "\n").split(/[\r\n]+/)
    .map(x => x.trimEnd()).filter(x => x.trim() && !FLASH_NOISE.test(x.trim())).filter((x, i, a) => x !== a[i - 1]).join("\n");
}
// The finished view of every flash-tool job: verdict, steps, facts, then the
// tool's own text folded away.
function flashDoneHtml(r) {
  const steps = flashSteps(r.phases), facts = (r.facts || []).filter(f => f && f[1]);
  return `<div class="flive fdone${r.ok ? "" : " bad"}" role="status"><div class="fhead"><b class="${r.ok ? "ok" : "bad"}">${r.ok ? "✓" : "✗"} ${esc(r.title)}</b>` +
    (steps.length ? `<span class="note">${flashSec(steps.reduce((n, p) => n + p.s, 0))}</span>` : ``) + `</div>` +
    (r.text ? `<div class="ftext">${esc(r.text)}</div>` : ``) +
    (steps.length && r.ok ? flashList(steps, false) : ``) +
    (facts.length ? `<dl>${facts.map(f => `<dt>${esc(f[0])}</dt><dd${f[2] ? ` class="mono"` : ``}>${esc(f[1])}</dd>`).join("")}</dl>` : ``) +
    flashTool(flashClean(r.raw)) + `</div>`;
}
function vbiosDone(j, file) {
  return {ok: j.ok, title: j.ok ? "The VBIOS was written" : "The VBIOS flash failed", phases: j.phases,
    text: j.ok ? "Turn the computer fully off and on again so the card loads the new VBIOS." : (j.error || "The flash tool reported a failure. Read its output before you try again."),
    facts: [["File", file, 1], ["Backup", j.backup && j.backup.path, 1]], raw: (j.output_tail || "") + pvRaw(j.post_verify)};
}
function eccDone(j) {
  const steps = j.steps || [], again = steps.some(x => x.step === "id-patch-flash");
  return {ok: j.ok, phases: j.phases,
    title: j.ok ? (j.dry_run ? "The test run passed" : "The ECC setting was written") : j.dry_run || (steps.length === 1 && steps[0].step === "dry-run") ? "The test run failed" : "The ECC patch failed",
    text: j.ok ? (j.dry_run ? "Nothing was written. You can turn on ECC now." : "Restart the computer. ECC is on after that; a normal restart is enough.")
      : (j.error || "Read the output of the flash tool before you try again."),
    facts: j.ok ? (again ? [["Read back", "Identical to what was written"],
        ["Card ID", "The InfoROM still had the card's old ID, so the console updated the ID and wrote it again. This is normal after the conversion."]] : [])
      : steps.map(x => [{"dry-run": "Test run", apply: "Write", "id-patch-flash": "Write with the new ID"}[x.step] || x.step, x.rc === 0 ? "Finished" : "Failed (code " + x.rc + ")"]),
    raw: steps.map(x => "--- " + (j.ok && again && x.step === "apply" && x.rc !== 0
      ? "first write: refused because of the old card ID. The next write replaced it, so the error below does not matter"
      : {"dry-run": "test run", apply: "write", "id-patch-flash": "write with the new card ID"}[x.step] || x.step) + " ---\n" + x.output).join("\n") || j.output_tail};
}
// adds the step times of the job that just ended
async function flashTimes(j, op) {
  const st = await gget("/api/flash/status");
  if (j && st && !st.running && st.op === op) j.phases = st.phases;
  return j;
}
function backupDone(j, what) {
  return j.error ? {ok: false, title: `The ${what} backup failed`, text: j.error, raw: j.output_tail}
    : {ok: true, title: `${what} backup saved and checked`, facts: [["File", j.path, 1], ["MD5", j.md5, 1]]};
}
const pvRaw = p => p ? "\n--- card after the flash ---\n" + (p.lspci || "") + "\n" + (p.nvidia_smi || "") : "";
function flashSay(id, text) { const el = document.getElementById(id); el.className = "logbox"; el.textContent = text; }
async function flashDone(id, op, r) {
  const el = document.getElementById(id);
  el.className = "logbox done"; el.innerHTML = flashDoneHtml(r);
  if (!op) return;
  // the step times come from the job that just ended
  try {
    const h = el.innerHTML, j = await (await fetch("/api/flash/status")).json();
    if (!j.running && j.op === op && el.innerHTML === h) el.innerHTML = flashDoneHtml({...r, phases: j.phases});
  } catch (e) {}
}
let flashTimer = null;
function flashWatch() {
  // runs only while a job does; ends itself
  if (flashTimer) return;
  let idle = 0;
  const tick = async () => {
    let j = null;
    try { j = await (await fetch("/api/flash/status")).json(); } catch (e) {}
    if (j && !j.error || j && j.op) {
      flashSeen(j);
      if (j.running) {
        idle = 0;
        const h = flashLiveHtml(j);
        for (const id of ["sw-live", "vb-live", "ir-live"]) {
          const el = document.getElementById(id);
          if (el && (id === "sw-live" || (id === "vb-live") === (j.op === "vbios"))) {
            if (el.__h !== h || !el.firstChild) { flashPaint(el, h); el.__h = h; }
          }
        }
      }
    }
    // a lost connection is not the end of a flash; keep asking for a while
    if (!j || !j.running) idle++;
    if (idle > (j ? 4 : 150)) {
      clearInterval(flashTimer); flashTimer = null;
      for (const id of ["sw-live", "vb-live", "ir-live"]) {
        const el = document.getElementById(id); if (el) { el.innerHTML = ""; el.__h = ""; }
      }
    }
  };
  flashTimer = setInterval(tick, 400); tick();
}
function flashSeen(j) {
  G.flash = {card: j.card || {}, running: !!j.running, op: j.op};
  const A = G.a100;
  if (!A) return;
  // a page opened during a job picks it up, and its result
  const slot = {vbios: "vbRes", ecc: "ecc"}[j.op], name = {vbios: "flash", ecc: "ecc"}[j.op];
  if (j.running && slot && !A.sw.busy) {
    A.sw.busy = name; A.sw.adopted = slot; G.sig = ""; renderGuide(); flashWatch();
  } else if (!j.running && A.sw.adopted) {
    A.sw[A.sw.adopted] = j.ok ? {ok: true, phases: j.phases, output_tail: (j.lines || []).join("\n")}
                              : {error: j.error || "The flash tool reported a failure. Read the output before trying again.", output_tail: (j.lines || []).join("\n")};
    A.sw.adopted = null; A.sw.busy = ""; G.sig = ""; renderGuide();
  }
}
function swCard() { return (G.flash && G.flash.card) || {}; }
// Memory window (PCI BAR1). One panel for both modes; the server repairs every
// affected card in one go.
const W = {st: null, busy: false, res: null};
function winBad() { return ((W.st && W.st.cards) || []).filter(c => c.problem); }
function winPanel(tech) {
  const bad = winBad(), n = bad.length, r = W.res;
  const list = bad.map(c => `<li>Card <span class="mono">${esc(c.bdf)}</span>${c.size_text ? ` asks for ${esc(c.size_text)}` : ""}</li>`).join("");
  let h = ``;
  if (W.busy)
    h = `<b class="warn">Fixing the memory window…</b><div class="note">This can take a minute. Do not turn the computer off.</div>`;
  else if (n)
    h = `<b class="warn">This computer did not give ${n === 1 ? "a card" : n + " cards"} the memory window ${n === 1 ? "it needs" : "they need"}.</b>` +
      `<div>The NVIDIA driver cannot use ${n === 1 ? "the card" : "these cards"} until this is fixed. ${n === 1 ? "The card is" : "The cards are"} not damaged.</div><ul style="margin:6px 0 6px 18px">${list}</ul>` +
      `<div class="mbtnrow"><button class="btn go" data-gact="winfix" type="button">Fix the memory window</button></div>` +
      `<div class="note">Sets the largest window that fits, for every card listed, and adds a startup job that repeats it after each power-on.</div>`;
  if (r && !W.busy) {
    const ok = Object.entries(r.fixed || {});
    if (ok.length)
      h += `<div><b class="ok">Fixed.</b> ${ok.map(([b, z]) => `Card <span class="mono">${esc(b)}</span> now has a ${esc(z)} window.`).join(" ")}</div>` +
        `<div class="note">${r.startup ? "The startup job is on, so this is repeated after every power-on." : "The startup job could not be added: " + esc(r.startup_error || "unknown reason") + "."}</div>`;
    if (r.error) h += `<div class="warn">Not fixed. ${esc(r.error)}</div>`;
  }
  if (!tech) return h;
  const cards = (W.st && W.st.cards) || [];
  return h + (cards.length
    ? `<div class="gtwrap"><table class="gtab still"><thead><tr><th>Card</th><th>Window size</th><th>Address</th><th>Driver</th></tr></thead><tbody>` +
      cards.map(c => `<tr><td class="mono">${esc(c.bdf)}</td><td>${esc(c.size_text || "not readable")}</td><td><span class="slv ${c.problem ? "e" : "g"}">${c.problem ? "missing" : "assigned"}</span></td><td>${esc(c.driver || "none")}</td></tr>`).join("") + `</tbody></table></div>` +
      `<div class="actrow" style="margin-top:12px"><div class="note"><b>Startup job: ${W.st.startup ? "on" : "off"}</b>. It sets the window again after every power-on.</div>` +
      `<button class="btn" data-gact="${W.st.startup ? "winoff" : "winon"}" type="button">${W.st.startup ? "Turn off the startup job" : "Turn on the startup job"}</button></div>`
    : `<div class="note">No GA100 card found.</div>`);
}
function winPaint() {
  const top = document.getElementById("g-window"), adv = document.getElementById("drv-window");
  const h = winPanel(false);
  if (top) { uiPaint("g-window", top, h); uiDisp(top, h ? "" : "none"); }
  if (adv) uiPaint("drv-window", adv, winPanel(true));
}
async function winPoll() {
  if (W.busy) return;
  const j = await gget("/api/memory-window");
  if (!j || !j.cards) return;
  const was = winBad().length; W.st = j; winPaint();
  if (winBad().length !== was) { G.sig = ""; renderGuide(); }
}
async function winDo(op) {
  const n = winBad().length;
  if (op === "fix" && !confirm(`Fix the memory window of ${n === 1 ? "1 card" : n + " cards"}?\n\n` +
      "The console sets a smaller window that fits this computer and has Linux detect the cards again. Nothing permanent is written to a card.\n\n" +
      "Save your work first: on some computers this can cause a freeze, and you would have to restart.")) return;
  if (W.busy) return;
  W.busy = op === "fix"; W.res = null; winPaint();
  const j = await gpost("/api/memory-window", {op, confirm: true}) || {error: "The console did not answer. Reload this page to see the result."};
  W.busy = false; if (op === "fix") W.res = j; else if (j.error) alert(j.error);
  winPaint(); await winPoll(); G.sig = ""; renderGuide();
}
function swBarNote() {
  return winBad().length ? `<div class="warn" id="sw-bar" style="margin-top:12px"><b>One thing is left:</b> this computer did not give the card its memory window. Use <a class="glink" href="#g-window">Fix the memory window</a> at the top of this page.</div>` : ``;
}
function swVbLoaded() {
  // read from the card: the A100 VBIOS reports its own subsystem id, but only
  // once a cold restart has loaded it
  const c = swCard();
  return c.device === "0x20b5" && !!c.subsystem_device && c.subsystem_device !== "0x1585";
}
function swVbFlash() {
  // the REAL Advanced flash control: its byte-exact confirm dialog, its
  // POST /api/vbios/flash, its post-verify panel — single implementation,
  // the guide only observes the verdict (same pattern as __burnVerdict)
  const A = a100();
  const b = document.getElementById("vb-flash");
  if (!b) { A.sw.vbRes = {error: "the VBIOS flash control is unavailable — reload the page"};
            G.sig = ""; renderGuide(); return; }
  A.sw.busy = "flash"; G.sig = ""; renderGuide();
  window.__vbVerdict = j => {
    const rom = window.__guideVbRom ? window.__guideVbRom() : null;
    window.__vbVerdict = null; A.sw.busy = ""; A.sw.vbRes = j; A.sw.vbFile = rom && rom.path;
    G.sig = ""; renderGuide();
    flashTimes(j, "vbios").then(() => { G.sig = ""; renderGuide(); });
  };
  window.__vbStarted = false;
  const was = b.disabled; b.disabled = false; b.click();
  if (!window.__vbStarted) {          // the confirm box was declined
    b.disabled = was; window.__vbVerdict = null;
    A.sw.busy = ""; A.sw.vbRes = {cancelled: true}; G.sig = ""; renderGuide();
  }
}
async function swBackup(k) {
  const A = a100();
  A.sw.busy = k; G.sig = ""; renderGuide(); flashWatch();
  const j = await gpost(k === "vb" ? "/api/vbios/backup"
                                   : "/api/inforom/backup",
                        {bdf: guidePlanBdf()});
  A.sw[k] = j || {error: "no response"};
  A.sw.busy = ""; G.sig = ""; renderGuide();
}
async function drvUnload() {
  // every Unload button: asks once more only when the desktop has the card open
  const none = {error: "The console did not answer. Reload this page."};
  let j = await gpost("/api/driver/op", {op: "unload", confirm: true}) || none;
  if (j.needs_desktop_stop && confirm("This computer's desktop is using the card.\n\nClose the desktop and unload the driver? " +
      "Unsaved work on that desktop is lost. It starts again when you press Load.\n\nIf you are using this page on that same desktop, open it on another device first."))
    j = await gpost("/api/driver/op", {op: "unload", confirm: true, stop_desktop: true}) || none;
  return j;
}
async function swUnload() {
  // the real unload ACTION — POST /api/driver/op, the same request the
  // Advanced card's button makes; the server's refusal (mock or otherwise)
  // lands verbatim, never a fake success
  const A = a100();
  A.sw.busy = "unload"; G.sig = ""; renderGuide();
  const j = await drvUnload();
  A.sw.unload = j || {error: "no response"};
  A.sw.busy = ""; G.sig = ""; renderGuide();
}
async function swEccDry() {
  const A = a100();
  A.sw.busy = "dry"; G.sig = ""; renderGuide(); flashWatch();
  const j = await gpost("/api/inforom/ecc", {bdf: guidePlanBdf(), dry_run: true});
  A.sw.eccDry = await flashTimes(j, "ecc") || {error: "The console did not answer. Reload this page."};
  A.sw.busy = ""; G.sig = ""; renderGuide();
}
async function swEccApply() {
  const A = a100();
  const msg = window.__guideEccConfirm
    ? window.__guideEccConfirm(window.__guideTargetBdf ? window.__guideTargetBdf() : "", "")
    : null;
  if (!msg) { A.sw.ecc = {error: "confirm text unavailable — reload the page (nothing was written)"};
              G.sig = ""; renderGuide(); return; }
  if (!confirm(msg)) {
    A.sw.ecc = A.sw.ecc && A.sw.ecc.ok ? A.sw.ecc : {cancelled: true};
    G.sig = ""; renderGuide(); return;
  }
  A.sw.busy = "ecc"; G.sig = ""; renderGuide(); flashWatch();
  const j = await gpost("/api/inforom/ecc", {bdf: guidePlanBdf(), confirm: true});
  A.sw.ecc = await flashTimes(j, "ecc") || {error: "The console did not answer. Do not turn the computer off; reload this page to see the result."};
  A.sw.busy = ""; G.sig = ""; renderGuide();
}
function swPill(st) {
  return `<span class="pill${st === "verified" ? " okl" : st === "skipped" ? " warnl" : ""}">${st === "verified" ? "done" : st === "waiting" ? "to do" : st}</span>`;
}
// Results the server confirmed for this card, kept so that the restart in the
// middle of this step does not show finished parts as not done.
function swSaved() {
  try { return (JSON.parse(localStorage.getItem("ga100.sw") || "{}"))[(D && D.serial) || "-"] || {}; }
  catch (e) { return {}; }
}
function swRemember(A) {
  if (!D || !D.serial) return;
  const have = swSaved(), add = ["vb", "ifr", "vbRes", "ecc"].filter(k => A.sw[k] && A.sw[k].ok && !have[k]);
  if (!add.length) return;
  try {
    const all = JSON.parse(localStorage.getItem("ga100.sw") || "{}");
    all[D.serial] = Object.assign(have, ...add.map(k => ({[k]: 1})));
    localStorage.setItem("ga100.sw", JSON.stringify(all));
  } catch (e) {}
}
function swSteps(A) {
  swRemember(A);
  const kept = swSaved(), ok = k => !!((A.sw[k] && A.sw[k].ok) || kept[k]);
  const okk = x => x === "verified" || x === "skipped";
  const st1 = A.sw.s1Skip ? "skipped"
    : (ok("vb") && ok("ifr")) ? "verified" : "waiting";
  const st2 = A.sw.s2Skip ? "skipped"
    : ok("vbRes") || swVbLoaded() ? "verified" : "waiting";
  const st3 = A.sw.s3Skip ? "skipped"
    : ok("ecc") ? "verified" : "waiting";
  const stR = swVbLoaded() ? "verified" : A.sw.s2Skip ? "skipped" : "waiting";
  return {st1: okk(stR) && st1 === "waiting" ? "skipped" : st1, st2, st3, stR, okk};
}
function swStepsSig(A) {
  return [A.sw.busy, swVbLoaded(), !!swCard().restart_due, winBad().length, !!(A.sw.vb && A.sw.vb.ok), !!(A.sw.ifr && A.sw.ifr.ok),
          !!(A.sw.vbRes && (A.sw.vbRes.ok || A.sw.vbRes.error)),
          !!(A.sw.eccDry && A.sw.eccDry.ok),
          !!(A.sw.ecc && (A.sw.ecc.ok || A.sw.ecc.error)),
          A.sw.s1Skip, A.sw.s2Skip, A.sw.s3Skip];
}
function guideSelChanged() {
  // §7 "selection change = queue edit = re-check": any toggle while the
  // queue still holds picker-owned entries PURGES those entries (manual/
  // Advanced rows stay) and latches stalePlan — the typed-BURN gate stays
  // disabled until a fresh Check rebuilds the queue from the CURRENT plan.
  if (window.__guideQueueHasPicker && window.__guideQueueHasPicker()) {
    G.stalePlan = true;
    if (window.__guideComposeQueue) window.__guideComposeQueue([]);
  }
}
function ensureInventory(force) {
  // exactly once per render-generation (§1.1); busy = retry-later (§7)
  if (G.invBusy || (G.invTried && !force)) return;
  G.invBusy = true; G.invTried = true;
  gget("/api/inventory").then(j => {
    G.invBusy = false;
    if (j && !j.error) { G.inv = j; G.invErr = null; G.invTries = 0; G.invGiveUp = false;
      // DESIGN DECISION (task-43 close, task 217 owner ruling): selection
      // and display agree on the derived default — an untouched boot
      // selection (no stored ga100.guideSel) becomes EVERY available
      // feature ticked (guideDefaultSel: the Full preset is then simply
      // the default); devid stays out until the identity consent exists
      // (never a silent identity inclusion), and at-target/blocked
      // members never join — they are satisfied or refused, not
      // selectable additions.
      if (!localStorage.getItem("ga100.guideSel")) {
        const want = guideDefaultSel();
        if (want.length !== G.sel.length) { G.sel = want; guideSelSave(); }
      }
    }
    else {
      G.invErr = (j && j.error) || "inventory fetch failed";
      // 226b: busyHoldError — the NEW planner-Refusal wording must ride
      // the same bounded retry-later UX as the old "card busy" line.
      if (busyHoldError(G.invErr) && !G.invGiveUp) {
        // retry-later UX, never an error toast — but BOUNDED (v2 minor e):
        // 5 timed retries, then honest give-up copy until Try again
        if (G.invTries < 5) {
          G.invTries++;
          setTimeout(() => { G.invTried = false; G.sig = ""; renderGuide(); }, 5000);
        } else G.invGiveUp = true;
      }
    }
    G.sig = ""; renderGuide();
  });
}
async function refreshPlan() {
  // task 222 option 4 (minimal honest): the simple-mode scheduler plans
  // the LIVE card via POST /api/ff/plan — while the view shows a saved
  // dump of ANOTHER card, that plan would silently target the plugged
  // card while the UI claims to show a saved one. Routing the burn-queue
  // planner at a dump would change what a queued burn MEANS, so the
  // scheduler PAUSES while browsing and the plan face says so.
  // task 226 F2 (contract): the plan recomputes ONLY on user intent —
  // (a) a feature-selection change, (b) entering/exiting browse mode,
  // (c) an explicit Recompute/Check action. NO page-presence trigger and
  // NO timer chain ever POSTs /api/ff/plan: on the live card the route
  // performs a fresh BAR0 fuse capture (card_lock + ff.capture), so
  // passive planning is real card traffic — zero of it without intent.
  if (window.__fuseBrowsing) {
    G.planPaused = true; G.plan = null; G.planErr = null; G.planBusy = false;
    G.planPending = false;
    G.sig = ""; renderGuide(); return;
  }
  G.planPaused = false;
  // generation guard (v2 minor a, P5-hygiene generalised): every refresh
  // issues a monotonically increasing REQUEST SEQUENCE; a reply older than
  // the newest issued is dropped for the WHOLE response path — G.plan, the
  // busy flag and its retry timer — so a late busy answer can never repaint
  // G.planBusy=true over a newer good plan.
  const seq = G.planSeq = G.planSeq + 1;
  const sel = guidePlanSel();
  if (!sel.length) { G.plan = null; G.planErr = null; G.planBusy = false;
                     G.planPending = false;
                     G.sig = ""; renderGuide(); return; }
  const j = await gpost("/api/ff/plan", {features: sel, bdf: guidePlanBdf()});
  if (seq !== G.planSeq) return;   // older than the newest issued — drop
  G.planPending = false;
  // 226b: busyHoldError — the NEW Refusal wording ("the card is locked by
  // another fuse operation…") must render the grey busy face, never the
  // red budget-style card (226R AREA 3 busy-wording split).
  if (j.error && busyHoldError(j.error)) {
    // addendum §7: busy = the card is held; the face says so and offers
    // Recompute. task 226 F2: the old 5 s/30 s setTimeout retry CHAIN is
    // GONE — a timer-driven re-POST is planning traffic without user
    // intent (exactly the contention class 225-F2 bans). The user
    // re-issues through the same debounced path when ready.
    G.planBusy = true; G.planErr = null;
  } else if (j.error) { G.planErr = j.error; G.planBusy = false; G.planBusyStreak = 0;  // budget/blocked stay verbatim
  } else { G.plan = j; G.planErr = null; G.planBusy = false; G.planBusyStreak = 0; }
  G.sig = ""; renderGuide();
}
// task 222: the live layer announces browsing-state changes; the guide's
// /api/ff/plan scheduler pauses while a saved dump is on screen and
// resumes (with a fresh plan) when the view returns to the present card.
document.addEventListener("fuse:browsing", () => {
  if (window.__fuseBrowsing) refreshPlan();
  else schedulePlan();
});
function guidePlanStale() {   // client age-check OFF THE CHECK RESPONSE (spec §3)
  return !!(G.checkAt && G.checkFresh &&
            (Date.now() - G.checkAt) > G.checkFresh * 1000) ||
    !!(window.__guideQueueState && window.__guideQueueState().expired);
}
function guideCheckMin() { return Math.max(1, Math.round((G.checkFresh || 300) / 60)); }
function guideCheckRanOut(s) {
  // the plan itself is fine, only the time limit on its check has passed
  return !!(s.queueChecked && s.queueN && guidePlanStale() && !guidePlanChanged() &&
            !G.stalePlan && !(G.checkRes && (G.checkRes.error || (G.checkRes.check || {}).error)));
}
function guidePlanChanged() { // selection no longer matches the checked plan
  const r = G.checkRes;
  if (!r || r.error || !r.check || !r.check.ok || !r.names) return false;
  // compare against the selection THIS pass composes (v2 BLOCKER: a held
  // Pass-2 tick is intentionally NOT in the checked queue — not a change)
  return r.names.slice().sort().join(",") !== guidePlanSel().slice().sort().join(",");
}
function guideBurnVerified(s) {
  // s5 done-face source — SERVER data only: a burn campaign that the guide
  // started (G.burnN0 marker) FINISHED (server `finished`) in burn mode and
  // EVERY burned record reports VERIFY OK / ALREADY BURNED in the server's
  // own /api/glitch/status stats. An untouched empty queue has no marker
  // and stays locked; a pruned-but-incomplete queue stays current (resume).
  const st = G.campaign || {};
  if (!G.burnN0 || !st.finished || !(st.params && st.params.mode === "burn"))
    return false;
  // G13/S6 (143 sweep): /api/glitch/status campaign state is bound to the
  // SLOT/session, not the chip — glitch_start stamps the chip witness at
  // campaign start (params.chip, echoed by status). It must equal the
  // CURRENTLY witnessed chip: a swap after finish (or a campaign with no
  // stamp, or no live witness to compare against) is NOT-VERIFIED. Never
  // silently true.
  const camChip = (st.params && st.params.chip) || null;
  const nowChip = (D && D.chip) || null;
  if (!camChip || camChip !== nowChip) return false;
  const burned = (st.stats && st.stats.burned) || [];
  return burned.length >= G.burnN0 &&
         burned.every(b => b.result === "VERIFY OK" || b.result === "ALREADY BURNED");
}
// ---- task 43: the ONE 'burns happened' detector (Revise -> locked gate) ----
// Window-open, queue-built and consent-typed are NOT permanence markers;
// only server-attributed verified burns (journal) or this session's
// server-verified finished campaign are. Never a stored step.
function guideBurnsHappened(s) {
  return guideHistMine().length > 0 || !!guideBurnVerified(s);
}
function guideDriverReattach() {
  // s2 revise — rides the SAME shipped POST /api/driver/op (op:"load");
  // the mock refuses verbatim, never a fake success (its refusal renders
  // through g2opBlock like every other guide driver op).
  if (G.busy) return;
  const msg = "Re-attach the graphics driver. Steps 3-5 stop working until " +
    "you free the card again. Nothing on the card is changed. (The boot " +
    "blacklist, if you ticked it, stays — remove it in the Advanced " +
    "console.)";
  if (!confirm(msg)) { G.sig = ""; renderGuide(); return; }
  (async () => {
    G.busy = true; G.opLog = null; G.sig = ""; renderGuide();
    let j;
    try {
      j = await (await fetch("/api/driver/op",
        {method: "POST", headers: {"Content-Type": "application/json"},
         body: JSON.stringify({op: "load", confirm: true})})).json();
    } catch (e) { j = {error: String(e)}; }
    G.opLog = [["load", j]]; G.busy = false;
    G.driver = await gget("/api/driver");
    G.sig = ""; renderGuide();
  })();
}
function guidePlanRevise() {
  // s3(plan) revise — pre-first-burn only (derive locks the step after).
  // Clears ONLY client state, names exactly what clears: the picker-owned
  // queue rows (manual/Advanced rows stay) + Recommended-default selection
  // via the shipped preset path (42-chip consistency by construction).
  // History/receipts untouched; zero POSTs of consequence.
  const nq = window.__guidePickerQueueCount ? window.__guidePickerQueueCount() : 0;
  const msg = "Re-open the plan. This removes the " + nq + " change" + (nq === 1 ? "" : "s") + " the " +
    "picker queued from the burn queue (rows you or the Advanced console " +
    "queued by hand stay) and resets the selection to the Minimal " +
    "defaults — your manual mixed state is not remembered, same as " +
    "switching to the Minimal button. Nothing on the card is changed; " +
    "the burn queue is the only thing cleared.";
  if (!confirm(msg)) return;
  if (window.__guideComposeQueue) window.__guideComposeQueue([]);
  G.stalePlan = false;
  guidePresetApply("recommended");
}
function guideHuntRevise() {
  // s4(glitch) revise — NEVER locked. Rides the existing stop-hunt /
  // revert-VRM controls (their own confirms stay verbatim); hunts spent
  // this boot are budget, not client state — the copy above says so.
  if (G.running) {
    const b = document.getElementById("gc-stop");
    if (b && !b.disabled) b.click();              // the real stop handler
  } else {
    const b = document.getElementById("gc-revert");
    if (b && !b.disabled) b.click();              // its own confirm dialog stays
  }
}
// ---- P4 step 6: per-pass receipts (§2.3 coldN) — SERVER verdicts only ----
// The burn journal (GET /api/burn/history) holds ONLY read-back-verified
// records ("verified" events per burn_history_api) — the receipt therefore
// never re-declares success client-side: a record appears in the receipt
// exactly when the server says it was verified. Attribution follows the
// queue-prune rule (loadBurnHist): an event counts only for its own serial.
function guideHistMine() {
  // task-129d: positively-attributed receipts only, from TWO channels:
  // (a) the selection-bound view (G.histMine, fetched by guideTick
  // through histSelQs), plus (b) the bench view's events whose serial
  // positively matches this card (queue-prune doctrine, unchanged).
  // Never a bare row-number match.
  // 141 HIT-1: channel (a) is only trustworthy wholesale when it came
  // from the server-EXACT ?chip= channel (G.histMineExact). The ?bdf=
  // fallback is SLOT history — the previous occupant's serial-tagged
  // events and bdf-unstamped events ride it — so on that channel the
  // pre-12939bf fail-closed rule is restored: keep only
  // e.serial === mine, and with NO serial of our own NOTHING is
  // attributable (the answer is []).
  const mine = (D && D.serial) || null;
  if (Array.isArray(G.histMine)) {
    const own = G.histMineExact ? G.histMine.slice()
      : (mine ? G.histMine.filter(e => e && e.serial === mine) : []);
    const key = e => e.ts + "|" + e.row + "|" + e.word;
    const seen = new Set(own.map(key));
    if (mine && Array.isArray(G.hist)) own.push(...G.hist.filter(
      e => e && e.serial === mine && !seen.has(key(e))));
    return own;
  }
  if (!mine || !Array.isArray(G.hist)) return [];
  return G.hist.filter(e => e && e.serial === mine);
}
function guideCurPass() {
  return passPending() ? 2 : 1;
}
function guideSelLabels(sel) {
  return sel.map(n => { const f = invFeatures().find(x => x.name === n);
                       return f ? plain150Scrub(f.label) : n; });
}
// ga100.receipts — the tiny BEFORE-snapshot per pass (the pre-reboot dump is
// the only moment the "before" number exists server-side; like ga100.guideSel
// this persists DATA, never the step: verdicts are re-read every render).
function receiptsLoad() {
  try { const r = JSON.parse(localStorage.getItem("ga100.receipts") || "[]");
        return Array.isArray(r) ? r.filter(x => x && x.pass) : []; }
  catch (e) { return []; }
}
function receiptsSave(rs) {
  try { localStorage.setItem("ga100.receipts", JSON.stringify(rs.slice(-6))); }
  catch (e) {}
}
function guideQueueRows() {
  try { return (JSON.parse(localStorage.getItem("ga100.burnQueue") || "[]"))
    .map(q => (q && q.customRow !== undefined) ? q.customRow : (q && q.row))
    .filter(r => typeof r === "number"); }
  catch (e) { return []; }
}
function receiptStash(passN, s) {
  const rs = receiptsLoad();
  if (rs.some(x => x.pass === passN && x.before_sm !== null)) return;
  const sk = rs.find(x => x.pass === passN);
  if (sk) { sk.before_sm = s.totals.have_data ? s.totals.sm_now : null;
            sk.ceiling_sm = s.totals.have_data ? s.totals.sm_max : null;
            sk.queued_rows = guideQueueRows(); }
  else rs.push({pass: passN, ts: new Date().toISOString(),
                before_sm: s.totals.have_data ? s.totals.sm_now : null,
                ceiling_sm: s.totals.have_data ? s.totals.sm_max : null,
                queued_rows: guideQueueRows()});
  receiptsSave(rs);
}
// guideReceiptFace(r) — PURE renderer: r is assembled ONLY from server
// payloads (journal events, dump totals, reboot status). Exposed on window
// so the CDP gate can feed it a server-SHAPED canned object and prove the
// renderer without hardware burns.
const hexWord = w => "0x" + (w >>> 0).toString(16).padStart(8, "0");
// burned rows by what they unlock. A row that serves several features is
// listed once, under the first; the others point to it.
function receiptGroups(records) {
  const groups = new Map();
  const at = k => { if (!groups.has(k)) groups.set(k, {title: GTITLE[k] || (k === "sm_speed" ? "Instruction speed" : "Other rows"), copy: GCOPY[k] || "", rows: [], also: []}); return groups.get(k); };
  const order = [...RECOMMENDED, "devid", "ecc", ...ENGINE_MEMBERS, "sm_speed", ...OPTIONAL_EXTRAS, ""];
  const lead = e => { const f = (e.about && e.about.features) || []; return order.find(k => f.includes(k)) || ""; };
  for (const e of records) {
    at(lead(e)).rows.push(e);
    for (const k of (e.about && e.about.features) || []) if (k !== lead(e)) at(k).also.push(e.row);
  }
  for (const g of groups.values()) g.rows.sort((a, b) => a.row - b.row);
  return order.filter(k => groups.has(k)).map(k => groups.get(k));
}
function guideReceiptFace(r) {
  const n = (r.records || []).length;
  const was = (r.before === null || r.before === undefined) ? "" : `${r.before} before, `;
  const max = (r.ceiling === null || r.ceiling === undefined) ? "" : ` (this card's maximum is ${r.ceiling})`;
  let h = `<div class="card" id="g6-receipt" style="margin:10px 0;padding:10px 12px">` +
    `<div><b class="ok">${n} row${n === 1 ? "" : "s"} written and verified.</b></div>` +
    `<div>` + (r.cold
      ? `Cores (SMs): ${was}<b>${esc(String(r.after))} now</b>${max}.`
      : `<span class="warn">No cold restart since this burn yet.</span> The new core count shows after it.`) + `</div>` +
    receiptGroups(r.records || []).map(g => `<div class="rcg"><b>${esc(g.title)}</b>` +
      (g.copy ? `<div class="note">${esc(g.copy)}</div>` : ``) +
      (g.rows.length ? `<details class="note"><summary>${g.rows.length} row${g.rows.length === 1 ? "" : "s"} burned</summary><div class="rcw"><table class="rct"><tr><th>Row</th><th>What it does</th><th>Value</th><th>Read back</th></tr>` +
        g.rows.map(e => `<tr><td>${esc(String(e.row))}</td><td>${esc((e.about && e.about.text) || "No description for this row.")}</td><td class="mono">${hexWord(e.word)}</td><td>correct, ${esc(String(e.ts || "").slice(11) || "time unknown")}</td></tr>`).join("") + `</table></div></details>` : ``) +
      (g.also.length ? `<div class="note">${g.rows.length ? "Also part of" : "Part of"} row ${esc(g.also.join(", "))}, listed above.</div>` : ``) + `</div>`).join("");
  h += `<div class="note">Card ${esc(r.serial || "serial unreadable")} · ${esc(r.bdf || "?")}` +
       (r.date ? ` · cold restart on ${esc(r.date)}` : ``) + `</div>`;
  if ((r.partial || []).length)
    h += `<div class="warn" style="margin-top:6px"><b>PARTIAL — ${r.partial.length} record${r.partial.length === 1 ? "" : "s"} ${r.partial.length === 1 ? "is" : "are"} still queued, not in the verified journal yet:</b> ` +
      `<span class="mono">${esc(r.partial.map(x => "row " + x).join(", "))}</span></div>` +
      `<div>The window closes; records still queued — run the hunt (step 4) and burn again inside a fresh window: the queue already holds exactly what is left. The journaled burns above are permanent.</div>` +
      `<div class="mbtnrow"><button class="btn" data-gact="step3" type="button">Open a fresh window (step 4)</button></div>`;
  h += `</div>`;
  return h;
}
window.guideReceiptFace = guideReceiptFace;
// the honest mock refusal captured from the REAL POST /api/system/reboot
// response (wired inside that existing handler) lands on the step-6 face
window.__guideRebootNote = j => {
  G.rebootNote = (j && j.note) || "reboot skipped in mock mode — host untouched";
  G.rebootRaw = JSON.stringify(j);
  G.sig = "";
  try { renderGuide(); } catch (e) {}
};
function guideReceiptText(r) {
  const lines = [
    "GA100 unlock receipt — pico-ga100vfi console",
    `PASS ${r.pass}: before ${r.before === null || r.before === undefined ? "?" : r.before}` +
      ` -> after ${r.after} SMs` +
      (r.ceiling === null || r.ceiling === undefined ? "" : ` (ceiling ${r.ceiling})`),
    `server-verified journal records: ${(r.records || []).length} (every listed record VERIFY OK)`,
    receiptGroups(r.records || []).map(g => g.title + (g.copy ? " - " + g.copy : "") +
      (g.also.length ? `\n  ${g.rows.length ? "also part of" : "part of"} row ${g.also.join(", ")}` : "") +
      g.rows.map(e => `\n  row ${e.row} word ${hexWord(e.word)} VERIFY OK ${e.ts || ""}  ${(e.about && e.about.text) || ""}`).join("")).join("\n"),
    `features: ${(r.features || []).join(", ")}`,
    `card: ${r.serial || "serial unreadable"}${r.serial_source ? " (" + r.serial_source + ")" : ""} ${r.bdf || ""}`,
    r.date ? `verified from a real power-off on ${r.date}` : `no cold cycle recorded yet`,
    (r.partial || []).length ? `PARTIAL — still queued: ${r.partial.join(", ")}` : `queue complete`,
  ];
  return lines.join("\n");
}
function guideSaveReceipt(r) {
  const body = guideReceiptText(r) + "\n\n--- JSON ---\n" + JSON.stringify(r, null, 1);
  try {
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([body], {type: "text/plain"}));
    a.download = "ga100-receipt-" + (r.pass || "x") + "-" +
      (r.serial || "card") + ".txt";
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 30000);
  } catch (e) {}
}
function guideReceiptData(s) {
  // assemble the receipt for the pass being certified RIGHT NOW — every
  // claim below is a server payload, the client only joins the views
  const passN = guideCurPass();
  const rs = receiptsLoad();
  const sk = rs.filter(x => x.pass === passN).pop() || null;
  const rb = G.reboot || {};
  return {
    pass: passN,
    before: sk ? sk.before_sm : null,
    after: s.totals.have_data ? s.totals.sm_now : null,
    ceiling: s.totals.have_data ? s.totals.sm_max
             : (sk ? sk.ceiling_sm : null),
    // a row written in two pulses is journaled twice; its last entry counts
    records: [...guideHistMine().reduce((m, e) => {
      const was = m.get(e.row);
      return !was || String(e.ts || "") >= String(was.ts || "") ? m.set(e.row, e) : m;
    }, new Map()).values()],
    cold: guideColdSinceBurn(),
    // names need the card's inventory; without it say nothing, not raw keys
    features: invFeatures().length ? guideSelLabels(G.sel) : [],
    partial: guideQueueRows(),
    serial: (D && D.serial) || null,
    serial_source: (D && D.serial_source) || null,
    bdf: (D && D.bdf) || null,
    date: (rb.ok && rb.at && guideColdSinceBurn()) ? new Date(rb.at * 1000).toISOString().slice(0, 10) : null,
    mem: (G.hbm && !G.hbm.error) ? "reported by the server — see details" : null,
  };
}
function schedulePlan() { G.planPending = true; clearTimeout(G.planT); G.planT = setTimeout(refreshPlan, 500); }
// 226b (226R AREA 3): ONE busy-wording recogniser for every face that must
// treat lock contention as "the card is held", never as an error. It knows
// BOTH vocabularies: the card_lock line "card busy — another fuse
// operation holds the lock" and the 226-F3 planner Refusal "the card is
// locked by another fuse operation (a dump, hunt or burn holds it right
// now)". Every older recogniser that only knew /card busy/ must classify
// the new wording as busy: grey note, never a red card.
function busyHoldError(s) {
  return /card busy|locked by another fuse operation|BlockingIOError|Errno 11|Resource temporarily unavailable/i
    .test(String(s == null ? "" : s));
}
// task 226 F3: plan-face error -> human text. The server quotes planner
// refusals verbatim (budget/blocked lines are already user language), but
// a generic handler can still surface a raw exception line
// ("BlockingIOError: [Errno 11] ..."). The plan face must NEVER render
// errno/type dumps at users; map the known classes and fall back to a
// plain sentence for anything that still smells like a raw error.
function planErrText(s) {
  s = String(s == null ? "" : s);
  if (busyHoldError(s))
    return "The card is busy — another fuse operation holds its lock. Nothing was changed; try again when it finishes.";
  if (/Errno\s*\d+|BlockingIO|Traceback/i.test(s))
    return "The plan could not be computed — a card read failed. Nothing was changed.";
  // 226b (226R AREA 3): close the exception-line fallthrough. gpost wraps
  // fetch/JSON failures as "TypeError: Failed to fetch" / "SyntaxError:
  // ... is not valid JSON", and LIVEBOOT stores MASTER_PLAN.__error =
  // String(e) — a residual raw "XxxError:" line must never render
  // verbatim on a plan face. Planner prose (no exception-class shape)
  // still passes through untouched.
  if (/^\s*[A-Za-z_]*Error\s*:/.test(s) || /Failed to fetch|is not valid JSON/i.test(s))
    return "The console could not reach the planner — nothing was changed; try again.";
  return s;
}
// ---- task 51: burn-space truth — slot math + scarcity tiers (client-only) --
// Every number comes from EXISTING payloads: X/Y/N are the plan summary's own
// rows_consumed / free_rows_after / free_rows (free_rows == /api/inventory
// free_rows); the zone numbers come from the EXISTING GET /api/ff/layout.
// Tier mapping (mirrors the p51 suite; derivation in rev-51):
//   comfortable: X*3 <  N                       — plan < 1/3 of free
//   careful:     X*3 >= N (and not scarce)      — plan >= 1/3
//   scarce:      X*3 >= 2N                       — plan >= 2/3, OR the
//     reserve trigger Y <= tail_reserve + buffer measured against the rows
//     actually reachable for future burns INSIDE the burn zone
//     (free_in_zone - X), NOT the raw CFG tail — every small-N card keeps
//     the raw tail beyond its append pool, so the raw reading would make
//     every plan scarce and the careful tier unreachable.
const GTIER_TIP = {
  comfortable: "Comfortable — plenty of room left for future changes.",
  careful: "Careful — this plan spends at least a third of your free space.",
  scarce: "Scarce — very little room left for anything after these burns.",
};
function guideSlotBudget() {
  const p = G.plan && !G.planErr ? G.plan : null;
  if (!p || !p.summary) return null;
  const X = p.summary.rows_consumed, N = p.summary.free_rows,
        Y = p.summary.free_rows_after;
  if (!(N > 0) || X > N) return null;
  if (X * 3 >= 2 * N) return {X: X, N: N, Y: Y, tier: "scarce"};
  const L = G.layout;
  if (L && L.burn_zone) {
    const reserve = L.tail_reserve + L.buffer;
    if (Y <= reserve && Math.max(0, L.free_in_zone - X) <= reserve)
      return {X: X, N: N, Y: Y, tier: "scarce"};
  }
  return {X: X, N: N, Y: Y, tier: X * 3 >= N ? "careful" : "comfortable"};
}
function ensureFFLayout() {
  // one lazy cached GET of the shipped layout route; a missing layout only
  // hides the zone-number explainer and the reserve-tier trigger — the
  // ratio tiers work from the plan summary alone.
  if (G.layout || G.layoutT) return;
  G.layoutT = setTimeout(() => { G.layoutT = 0; }, 15000);
  (async () => {
    const bdf = guidePlanBdf();
    const j = await gget("/api/ff/layout" +
      (bdf ? "?bdf=" + encodeURIComponent(bdf) : ""));
    if (j && !j.error && j.burn_zone) { G.layout = j; G.sig = ""; renderGuide(); }
  })();
}
function guideBurnSpaceLine(b) {
  return `This plan <b>uses ${b.X} of your ${b.N} free slots</b> — ` +
    `<b>${b.Y} left after these burns</b>.`;
}
// task 119 (spec rev-118): the COMBINED BURN LIST — every planned
// write of the WHOLE selection, one row per physical slot, rendered
// straight from the plan payload's `combined` section (the exact
// make_plan Records the burn queues — zero client-side math). The
// Download button saves the server's own markdown string for the SAME
// rows; GET /api/ff/combined.md re-serves byte-identical bytes from the
// same builder, so file and section cannot diverge.
function gCombBits(t) {
  const p = [];
  if ((t.cleared || []).length) p.push("bits cleared " + t.cleared.join(","));
  if ((t.set || []).length) p.push("bits set " + t.set.join(","));
  return t.feature + ": " + p.join(", ");
}
function gCombHex(v, n) {
  return "0x" + ("00000000" + ((v >>> 0).toString(16).toUpperCase())).slice(-n);
}
function gCombinedFace(c) {
  if (!c) return "";
  if (c.error) return `<details class="note" id="gcombined">` +
    `<summary>combined burn list (all selected features)</summary>` +
    `<div class="note"><b class="bad">The combined list refused to ` +
    `render:</b> ${esc(c.error)}</div></details>`;
  const body = (c.rows || []).map(r =>
    `<tr class="gburnrow" data-row="${r.row}" data-chain="${r.chain}"` +
    ` data-block="${r.block}"><td class="mono">${r.row}</td>` +
    `<td class="mono">chain ${r.chain} block ${r.block}</td>` +
    `<td class="mono">${gCombHex(r.before, 4)}</td>` +
    `<td class="mono">${gCombHex(r.after, 4)}</td>` +
    `<td class="mono">${gCombHex(r.ffWord, 8)}</td>` +
    `<td>${esc((r.touching || []).map(gCombBits).join("; "))}</td>` +
    `<td>${esc((r.features || []).join(" + "))}` +
    (r.shared ? `<span class="pill gshared-badge">shared: ` +
      `${esc((r.features || []).join("+"))}, one write</span>` : ``) +
    (r.disputed ? `<div class="note">field attribution disputed — this` +
      ` block's meaning is not documented (rules unchanged)</div>` : ``) +
    `</td></tr>`).join("");
  let h = `<details class="note" id="gcombined">` +
    `<summary>combined burn list (all selected features)</summary>` +
    `<div class="note">Every permanent write of your whole selection, ` +
    `<b>once per physical slot</b>: when several features change the same` +
    ` word the planner merges them into <b>one burn</b>, never two.</div>` +
    `<table class="pbtable" id="gcombined-table"><thead><tr><th>Row</th>` +
    `<th>Block</th><th>Current word</th><th>Merged target</th>` +
    `<th>FF word</th><th>Bits moved</th><th>Features touching the word` +
    `</th></tr></thead><tbody>` + body + `</tbody></table>`;
  if (!(c.rows || []).length)
    h += `<div class="note">No fuse-word writes planned for this ` +
         `selection.</div>`;
  const iv = c.invariant || {};
  h += `<div class="note">${esc(iv.floor || "")}</div>` +
    `<div class="note">${esc(iv.unique || "")}</div>` +
    `<div class="note">${esc(iv.zeroDelta || "")}</div>` +
    `<div class="note">${esc(c.attributionNote || "")}</div>` +
    `<div class="mbtnrow"><button class="btn" data-gact="combodl"` +
    ` type="button">Download combined burn list (markdown)</button>` +
    `</div></details>`;
  return h;
}
// task-226 (owner: the pre-burn review was "not complete" — it showed only
// the FF fuse-word writes and silently omitted the column-bit writes and the
// IFF boot instructions that the queue will actually burn). ONE complete
// review of EVERY permanent write, grouped: (1) FF fuse words via the
// existing combined list, (2) column fuse bits (plan.column_records),
// (3) IFF boot instructions (plan.iff_records — e.g. the ss_override tuple),
// (4) IFF retarget patches (plan.iff_patches — task 219: p2p's header/data
// pair rewrites EXISTING boot rows; the queue counted them but this review
// used to omit them, breaking f9d392e's "EVERY permanent write" promise).
// Summary counts up front so nothing burns that the user did not see.
// rows physically written: two option bits on one row are one write
// The master plan shows the SAME groups as the Simple picker (GCARD_GROUPS is
// the one list). Display only: queue and burn order come from the payload. A
// record that serves several features sits in the first group that has one.
function masterSections(groups) {
  const secs = GCARD_GROUPS.map(g => ({id: g.id, title: g.title, items: [], notes: []}));
  const home = names => secs.find((x, i) =>
    GCARD_GROUPS[i].names.some(n => names.includes(n))) || secs[secs.length - 1];
  const GROUP_HOME = {"fpf-columns": "full", "ff-chain1": "main", "ff-chain2": "main",
                      "iff-ss": "main", "iff-retarget-p2p": "extras",
                      "fpf-extra-opengl": "extras", "fpf-extra-vgx": "extras"};
  const pairs = new Set();
  for (const g of groups) {
    if (g.blocked || g.reason || g.refusal || g.note || g.alreadyBurned || (g.refusals || []).length)
      (secs.find(x => x.id === GROUP_HOME[g.id]) || secs[0]).notes.push(g);
    for (const e of g.entries) {
      if (e.srcKind === "direct") {   // row and mirror partner are one change
        const k = e.rows.map(r => r.row + ":" + r.word).sort().join("+");
        if (pairs.has(k)) continue;
        pairs.add(k);
      }
      home(String((e.src || {}).feature || "").split(" + ")).items.push({g, e});
    }
  }
  return secs;
}
function gPlanRows(plan) {
  return ((plan.combined || {}).rows || []).length +
    new Set((plan.column_records || []).map(r => r.row)).size +
    (plan.iff_records || []).length + (plan.iff_patches || []).length;
}
function gFullBurnReview(plan) {
  if (!plan) return "";
  const comb = plan.combined || {};
  if (comb.error) return gCombinedFace(comb);   // refuse-face unchanged
  const col = plan.column_records || [];
  const iff = plan.iff_records || [];
  const pat = plan.iff_patches || [];
  const ffN = (comb.rows || []).length;
  const total = ffN + col.length + iff.length + pat.length;
  let h = `<div class="note" style="margin-top:8px"><b>Complete burn review — ` +
    `${total} permanent write${total === 1 ? "" : "s"}:</b> ${ffN} FF fuse word` +
    `${ffN === 1 ? "" : "s"}, ${col.length} column fuse bit${col.length === 1 ? "" : "s"}, ` +
    `${iff.length} IFF boot instruction${iff.length === 1 ? "" : "s"}, and ` +
    `${pat.length} IFF retarget patch${pat.length === 1 ? "" : "es"}. These are ` +
    `exactly what this check verified — review every group below before arming.</div>`;
  h += gCombinedFace(comb);
  if (col.length) {
    h += `<details class="note" id="gcolbits"><summary>column fuse bits ` +
      `(${col.length}) — native option OTP, one bit each</summary>` +
      `<table class="pbtable"><thead><tr><th>Row</th><th>Bit</th><th>Field</th>` +
      `<th>Current word</th><th>Target word</th></tr></thead><tbody>` +
      col.map(r => `<tr><td class="mono">${r.row}</td><td class="mono">${r.bit}</td>` +
        `<td>${esc(r.name || "")}</td><td class="mono">${gCombHex(r.before, 8)}</td>` +
        `<td class="mono">${gCombHex(r.after, 8)}</td></tr>`).join("") +
      `</tbody></table></details>`;
  }
  if (iff.length) {
    h += `<details class="note" id="giffrec"><summary>IFF boot instructions ` +
      `(${iff.length}) — executed at every boot, permanent</summary>` +
      `<table class="pbtable"><thead><tr><th>Row</th><th>Word</th><th>Register</th>` +
      `<th>Role</th></tr></thead><tbody>` +
      iff.map(r => `<tr><td class="mono">${r.row}</td><td class="mono">${gCombHex(r.word, 8)}</td>` +
        `<td class="mono">${r.address === undefined ? "" : gCombHex(r.address, 8)}</td>` +
        `<td>${esc(r.role || "")}</td></tr>`).join("") +
      `</tbody></table></details>`;
  }
  if (pat.length) {
    // task 219: p2p's retarget pair rides plan.iff_patches — it rewrites
    // EXISTING boot rows (never append slots). Same row-by-row honesty as
    // every other group: before/after words, target register, role.
    h += `<details class="note" id="giffpatch"><summary>IFF retarget patches ` +
      `(${pat.length}) — existing boot rows rewritten, executed at every boot, permanent</summary>` +
      `<table class="pbtable"><thead><tr><th>Row</th><th>Word before</th><th>Word after</th>` +
      `<th>Target register</th><th>Role</th></tr></thead><tbody>` +
      pat.map(r => `<tr><td class="mono">${r.row}</td><td class="mono">${gCombHex(r.before, 8)}</td>` +
        `<td class="mono">${gCombHex(r.after, 8)}</td>` +
        `<td class="mono">${r.address === undefined ? "" : gCombHex(r.address, 8)}</td>` +
        `<td>${esc(r.role || "")}</td></tr>`).join("") +
      `</tbody></table></details>`;
  }
  return h;
}
function guideBurnSpaceTruth() {
  // plain-voice explainer naming the card's OWN zone numbers (layout-only)
  const L = G.layout;
  if (!L || !L.burn_zone) return ``;
  return `<div class="note" id="gburnspace">Burn space in plain words: every fuse ` +
    `change is written into a blank slot in the card's fuse-record ` +
    `region (rows ${L.ff_start}–${L.ff_end}). Each burn spends one slot ` +
    `forever — slots never grow back, and a wrong value can only be ` +
    `answered by a LATER record.</div>` +
    `<div class="note">The console keeps some rows free: rows ` +
    `${L.sm_zone[0]}–${L.sm_zone[1]} so cores that turn out bad can be ` +
    `switched back off (${L.sm_reserve} rows), rows ${L.revert_zone[0]}–` +
    `${L.revert_zone[1]} as an undo/fix area (${L.tail_reserve} rows), and ` +
    `${L.buffer} rows always left blank right after the last burned row. ` +
    `Open for new records today: rows ${L.burn_zone[0]}–${L.burn_zone[1]} ` +
    `(${L.free_in_zone} of them free).</div>`;
}
function gcheckBox(f) {
  // §1.2: blocked = disabled + verbatim reason as tooltip (never
  // selectable); at-target = checked AND locked (re-selecting is a no-op).
  const sel = G.sel.includes(f.name), blocked = f.status === "blocked",
        at = f.status === "at-target";
  return `<input type="checkbox" class="gcbox" id="gcb-${f.name}" data-feat="${f.name}"` +
    ((sel || at) ? ` checked` : ``) + (blocked || at ? ` disabled` : ``) +
    (blocked ? ` title="${esc(f.blocked)}"` : ``) + `>`;
}
// rev-123 B2: one PHYSICAL-PRESENCE evidence row per HBM stack for
// the VRAM plan card, built from /api/hbm's presence fields (server
// derives them from pure reads: FBPA unicast CFG1 responders + the
// DISABLE/DEFECTIVE fuse classification). The harvest-dark stack is the
// unlock target and its presence is NOT provable read-only — the card
// says so instead of implying silicon.
function gcStackEv(s) {
  const dark = (s.dead_fbpas || []).length;
  const fbps = "FBP " + (s.fbp || []).join(",");
  let line;
  if (s.presence === "responding")
    line = `stack ${s.letter} (${fbps}) — present: FBPA unicast CFG1 answers` +
           ` (${(s.live_fbpas || []).join(",")})`;
  else if (s.presence === "dark-harvested")
    line = `stack ${s.letter} (${fbps}) — unlock target: PRESENCE UNPROVEN ` +
           `(all ${dark} FBPAs dark; harvest fuse = disabled, not defective)`;
  else if (s.presence === "dark-defective")
    line = `stack ${s.letter} (${fbps}) — absent per the FBP6/11 ` +
           `dummy-position finding (defective fuse)`;
  else
    line = `stack ${s.letter} (${fbps}) — presence unknown` +
           (s.presence_evidence ? ` (${s.presence_evidence})` : "");
  return `<div class="note mono" style="font-size:10.5px">${esc(line)}</div>`;
}
// 227b2 R2 (visible-language law, owner 2026-12-09: no lectures in faces):
// two ss_override bench-record notes arrive verbatim from /api/inventory
// carrying machine vocabulary — burn-journal naming, dump serials, the
// row-tuple lecture. The face shows the human consequence; the verbatim
// record line rides the title= tooltip (audit-on-hover), never the body.
// Pure copy mapping — no provenance class is upgraded or downgraded.
const NOTE_HUMAN = [
  [/^burned on four bench cards \(burn journal\)/,
   "Proven on bench cards — read back and verified after burning."],
  [/^Burns as one campaign tail/,
   "Burns together as one pass, after the fuse records (boot-instruction words last)."],
];
function gcNoteFace(n) {
  // task 229: server-payload notes pass through the client mapper too —
  // the visible face is mapped (retired tokens never render in innerText)
  // and the raw line stays in title= (audit-on-hover) AND in a hidden
  // span so the card's textContent keeps the payload verbatim — the same
  // hidden audit-span channel p60 D1/D2 pins for the plan table.
  for (const [re, human] of NOTE_HUMAN)
    if (re.test(n))
      return `<div class="note" title="${esc(n)}">${esc(human)}</div>`;
  const shown = plain150Scrub(n);
  if (shown === n) return `<div class="note">${esc(n)}</div>`;
  return `<div class="note" title="${esc(n)}">${esc(shown)}` +
         `<span hidden class="rawline">${esc(n)}</span></div>`;
}
function gcCard(f) {
  // face = what a first-time user needs to decide; every technical line
  // (planner summary, notes, evidence, cost) sits in the Details fold
  const blocked = f.status === "blocked", at = f.status === "at-target";
  const on = G.sel.includes(f.name) || at;
  const over = G.planErr && G.lastTog === f.name;   // budget error marks the card
  const tags =
    (COLSET[f.name] ? `<span class="gctag gc-col">COLUMN</span>` : ``) +
    (f.per_die ? `<span class="gctag gc-die" title="The console RECOMPUTES chain-1 words from the SHOWN card's own defect readouts — never the tested recipe's words.">PER-DIE VALUES</span>` : ``);
  const cost = at ? `` : `<div class="gccost">${esc(f.name === "devid" ? IDENTITY_COST
    : RECOMMENDED.includes(f.name) ? "Permanent."
    : REDSET[f.name] ? COST_RED : COST_YELLOW)}</div>`;
  const notesHtml = (f.notes && f.notes.length)
    ? f.notes.map(gcNoteFace).join("") : ``;
  // rev-123 B2: per-stack presence evidence — never claims a stack is
  // physically present on evidence it does not have.
  const gapLine = ((G.hbm && (G.hbm.stacks || [])[0] || {}).identity_gap) ||
    "vendor/device ID needs the I1500 DEVICE_ID sweep (writes; driver/" +
    "gpcprobe only) — not determinable on the driver-less zero-write path";
  const vramEv = f.name === "vram" && G.hbm && !G.hbm.error
    ? `<div data-hbm-evidence="1"><div class="note"><b>HBM stack presence` +
      ` (driver-less evidence):</b></div>` +
      (G.hbm.stacks || []).map(gcStackEv).join("") +
      `<div class="note mono" style="font-size:10px">identity gap: ` +
      `${esc(gapLine)}</div></div>`
    : f.name === "vram" && G.hbm && G.hbm.error
      ? `<div class="note" data-hbm-evidence="err">HBM presence evidence ` +
        `unavailable on this reader (${esc(G.hbm.error)}); this card ` +
        `claims no physically present stack it cannot show.</div>`
      : "";
  const title = GTITLE[f.name] || plain150Scrub(f.label);
  const ticked = G.sel.includes(f.name);
  let side = "";
  let face = `<div class="gcname"><label class="gcheck${blocked ? " gdis" : ``}" for="gcb-${f.name}">` +
    gcheckBox(f) + `<span>${esc(title)}</span></label></div>` +
    `<div class="gcbenefit">${esc(GCOPY[f.name] || "")}</div>`;
  if (blocked) {
    face += `<div class="gcstate"><span class="bad">${esc(plain150All(f.blocked))}</span></div>`;
    side = "Not available";
  } else if (at) side = `<div class="gcstate"><b class="ok">Already unlocked on this card</b></div>`;
  else {
    const m = (f.summary || "").match(/(\d+) -> (\d+)/);
    if (m && (f.name === "sms" || f.name === "vram"))
      side = `<div class="gcfact">${m[1]} → ${m[2]} ${f.name === "sms" ? "cores" : "memory groups"}</div>`;
    if (f.name === "p2p" && ticked)
      face += `<div class="note"><b>Ticked: 2 experimental retarget burns ARE in this plan</b> (not proven on a real card yet — it cannot be undone).</div>`;
    if (f.name === "devid" && !ticked)
      side = "Asks for your agreement";
    if (over) face += `<div class="gcbudget-err">${esc(planErrText(G.planErr))}</div>`;
  }
  let more = "";
  if (plain150Scrub(f.label) !== title)
    more += `<div class="note">${esc(plain150Scrub(f.label))}</div>`;
  more += tags;
  if (!blocked && !at) {
    const sumShown = plain150Scrub(f.summary || "");
    more += `<div class="gcstate">${esc(sumShown)}` +
      (f.summary && sumShown !== f.summary
        ? `<span hidden class="rawline">${esc(f.summary)}</span>` : ``) +
      `</div>`;
  }
  more += notesHtml + vramEv + cost;
  if (f.defects)
    more += `<div class="note"><b>Why these numbers:</b> ${esc(plain150Scrub(f.defects))}</div>`;
  more += `<div style="margin-top:6px"><a class="glink" href="#" data-gact="advfeat" data-feat="${f.name}">more details →</a></div>`;
  return `<div class="gcard${on ? " gc-on" : ``}${blocked ? " gc-blocked" : ``}${over ? " gc-over" : ``}${G.presetAnim && G.presetAnim[f.name] ? " gc-anim" : ``}" data-gc="${f.name}">` +
    `<div class="gcmain">${face}</div><div class="gcside">${side}</div>` +
    `<details class="note gcmore"><summary>Details</summary>${more}</details>` +
    `</div>`;
}
// ---- task 217: the collapsed engines card -------------------------------
// Owner ruling: "if someone wants to unlock their gpu what would be the
// reason not having the feature that can be unlocked regardless if you
// need it" — the picker presents ONE decision per decision surface. The
// five shared-word engines (nvdec, nvjpg, ofa, mig, nvlink — they ride
// the same topology words) collapse into a single card; every other
// feature keeps its own card (unique copy/gates: contested flags,
// identity consent, p2p warning, SS permanence).
function guideCardList() {
  // The picker's card list: every inventory entry, with the HEALTHY
  // engines merged into ONE card placed at the first member's slot.
  // Merge only healthy members: a blocked engine (e.g. a CP-dead
  // decoder) stays its OWN card so the server's verbatim refusal is
  // unmissable; an at-target engine likewise keeps its own card —
  // 'already unlocked' is a per-engine fact and the collapsed tick must
  // never fight a locked input.
  const fs = invFeatures();
  const healthy = ENGINE_MEMBERS.filter(n => invState(n) === "available");
  const out = [];
  let placed = false;
  fs.forEach(f => {
    if (f.name === "sm_speed") return;   // stays in Advanced
    if (healthy.indexOf(f.name) >= 0) {
      if (!placed) {
        out.push({collapsed: ENGINE_CARD, members: healthy, group: "full"});
        placed = true;
      }
      return;
    }
    out.push({f: f, group: GCARD_GROUPS.find(g => g.names.indexOf(f.name) >= 0)?.id || "extras"});
  });
  if (!placed && healthy.length)
    out.push({collapsed: ENGINE_CARD, members: healthy, group: "full"});
  return out;
}
function gcGroupsHtml(cards) {
  return GCARD_GROUPS.map(g => {
    const mine = cards.filter(c => c.group === g.id);
    if (!mine.length) return "";
    const body = `<div class="gcards">` + mine.map(c =>
      c.collapsed ? gcEngineCard(c.members) : gcCard(c.f)).join("") + `</div>`;
    if (g.fold) {
      const open = G.extrasOpen === true || mine.some(c =>
        c.collapsed ? c.members.some(n => G.sel.indexOf(n) >= 0)
                    : G.sel.indexOf(c.f.name) >= 0);
      return `<details class="gcgroup" data-gcgroup="${g.id}"${open ? " open" : ``}>` +
        `<summary><span class="gcgroup-h">${esc(g.title)}</span>` +
        `<span class="gcgroup-b">${esc(g.blurb)}</span></summary>` + body + `</details>`;
    }
    return `<section class="gcgroup" data-gcgroup="${g.id}">` +
      `<div class="gcgroup-head"><span class="gcgroup-h">${esc(g.title)}</span>` +
      (g.blurb ? `<span class="gcgroup-b">${esc(g.blurb)}</span>` : ``) + `</div>` + body + `</section>`;
  }).join("");
}
function gcEngineCard(members) {
  // ONE tick for the shared-word engines: it maps onto the member keys
  // in G.sel (guideEngineTog) — the plan plumbing never sees this card,
  // only the member keys (single source of truth). The card's sheet
  // lists each engine's OWN status/notes/rows (dsEnginesSheet).
  const on = members.every(n => G.sel.indexOf(n) >= 0);
  const names = members.map(n => {
    const f = invFeatures().find(x => x.name === n);
    return f ? (GTITLE[n] || f.label) : n;
  }).join(", ");
  const anim = G.presetAnim && members.some(n => G.presetAnim[n]);
  return `<div class="gcard${on ? " gc-on" : ""}${anim ? " gc-anim" : ""}" data-gc="${ENGINE_CARD}"` +
    ` data-engines="${members.join(" ")}">` +
    `<div class="gcmain"><div class="gcname"><label class="gcheck" for="gcb-${ENGINE_CARD}">` +
    `<input type="checkbox" class="gcbox" id="gcb-${ENGINE_CARD}"` +
    ` data-feat="${ENGINE_CARD}"${on ? " checked" : ""}>` +
    `<span>${esc(ENGINE_LABEL)}</span></label></div>` +
    `<div class="gcbenefit">Turns on: ${esc(names)}.</div></div><div class="gcside"></div>` +
    `<details class="note gcmore"><summary>Details</summary>` +
    `<div class="note">${esc(GCOPY[ENGINE_CARD])}</div>` +
    `<div class="note">One tick covers all of these. To choose them one by one, use Advanced.</div>` +
    `<div class="gccost">${esc(COST_YELLOW)}</div>` +
    `<div style="margin-top:6px"><a class="glink" href="#" data-gact="advfeat"` +
    ` data-feat="${ENGINE_CARD}">more details →</a></div></details>` +
    `</div>`;
}
function guideEngineTog(checked) {
  // The collapsed card's ONE decision mapped onto G.sel: ticking sets
  // ALL member keys, clearing removes ALL of them. guidePlanSel, the
  // plan POST and every server guard stay UNCHANGED — they only ever
  // see the member keys (one source of truth).
  const members = ENGINE_MEMBERS.filter(n => invState(n) === "available");
  if (!members.length) return;
  if (checked)
    members.forEach(n => { if (G.sel.indexOf(n) < 0) G.sel.push(n); });
  else
    G.sel = G.sel.filter(x => members.indexOf(x) < 0);
  G.lastTog = ENGINE_CARD;
  guideSelSave();            // selection ONLY — step state stays derived
  G.planErr = null;
  guideSelChanged();         // §7: selection change = queue edit
  schedulePlan();            // 500 ms debounce → budget line refresh
}
async function guideCheckPlan() {
  // task 222: the Check path composes a burn queue from the LIVE card —
  // refused while browsing a saved dump (same pause as refreshPlan).
  if (window.__fuseBrowsing) {
    G.checkRes = {error: "paused: browsing saved dump — press Back to " +
                         "current first (the burn planner follows the view)"};
    G.sig = ""; renderGuide(); return;
  }
  // Compose the pass queue from POST /api/ff/plan through the EXISTING
  // queue funcs, then run the EXISTING Check queue handler — every server
  // gate (check_queue fingerprint, burn order, placement) stays on the
  // server; the guide adds none.
  if (G.busyCheck) return;
  // Direct-write words are composed from the shown rows: never compose a
  // queue from a read whose passes disagreed.
  if (D.read_stable === false) {
    G.checkRes = {error: "the last card read was disturbed, so its rows cannot be trusted — scan the card again, then check the plan"};
    G.sig = ""; renderGuide(); return;
  }
  G.busyCheck = true; G.checkRes = null; G.sig = ""; renderGuide();
  const sel = guidePlanSel();
  const pr = await gpost("/api/ff/plan", {features: sel, bdf: guidePlanBdf()});
  if (pr.error) G.checkRes = {error: pr.error};
  else {
    G.plan = pr; G.planErr = null;
    const n = window.__guideComposeQueue ? window.__guideComposeQueue(pr.queue) : -1;
    if (n < 0) G.checkRes = {error: "queue machinery unavailable — reload the page"};
    else {
      const chk = window.__guideCheckQueue ? await window.__guideCheckQueue()
                                           : {error: "check machinery unavailable — reload the page"};
      G.checkRes = {composed: n, check: chk,
                    names: sel.slice(),
                    counts: pr.summary};
      // freshness bookkeeping drives the s4 client-side age-check (§3):
      // the window is the SERVER's fresh_s, never a client-side literal
      G.checkAt = chk.ok ? Date.now() : 0;
      G.checkFresh = chk.ok ? chk.fresh_s : 0;
      // a fresh Check rebuilt the queue from the CURRENT plan (§7 satisfied)
      if (chk.ok) G.stalePlan = false;
    }
  }
  G.busyCheck = false; G.sig = ""; renderGuide();
}
async function guideHunt() {
  if (G.busyHunt) return;
  G.busyHunt = true; G.huntErr = null; G.sig = ""; renderGuide();
  // THE campaign builder the Advanced UI uses (one builder for every
  // campaign start) — classify only, recommended defaults, window held;
  // the simple-mode hunt budget is 4000 attempts (the server clamps).
  const body = window.__campaignBody ? window.__campaignBody("classify") : null;
  const j = body ? await gpost("/api/glitch/start", Object.assign(body, {max_attempts: 4000}))
                 : {error: "campaign builder unavailable — reload the page"};
  if (j.error) G.huntErr = j.error; else G.huntDoneNote = null;
  G.busyHunt = false; G.sig = ""; renderGuide();
}
// What each shot result means to the person watching, best first.
const HUNT_KINDS = [
  ["open", "Window open", "the lock opened"],
  ["close", "Close", "part of the lock reacted the right way"],
  ["some", "Some effect", "the card noticed, but not in the right way"],
  ["none", "No effect", "too gentle, or at the wrong moment"],
  ["strong", "Too strong", "the card dropped out for a moment, then reconnects by itself"],
  ["unread", "No reading", "the card gave no usable answer; usually clears by itself"]];
const HUNT_KIND_OF = {goldilocks: "open", hit: "close", warm: "close", crc_fail: "some",
                      under: "none", over: "strong", lost: "strong", poisoned: "unread"};
function huntTime(sec) {
  if (sec === null || sec === undefined) return "—";
  const h = Math.floor(sec / 3600), m = Math.floor(sec / 60) % 60;
  return h ? h + " h " + m + " min" : m ? m + " min " + (sec % 60) + " s" : sec + " s";
}
function huntStalled() {
  // no new shot for much longer than the rest between shots
  const c = G.campaign || {}, rest = Number((c.params || {}).cooldown_s) || 1;
  return !!(c.running && G.tally && Date.now() - G.tally.t > (30 + 3 * rest) * 1000);
}
// Why each shot was fired: [plain words, technical name]
const HUNT_WHY = {known: ["Known settings", "known"], short: ["Short pulse", "short_pulse"],
  seed_1d: ["Finding the voltage", "seed_1d"], bracketing: ["Narrowing the voltage", "bracketing"],
  coarse: ["New timing", "coarse"], untried: ["Near a close shot", "refine"],
  hit_arm: ["Repeating the best", "hit_arm"], cluster_best: ["Repeating the best", "cluster_best"],
  fixed: ["Fixed settings", "fixed"]};
const HUNT_TECH = {goldilocks: "HOLD", hit: "HIT", warm: "WARM", crc_fail: "CRC_FAIL",
  under: "UNDER", over: "OVER", lost: "LOST", poisoned: "POISON"};
const HUNT_TECH_KIND = {open: "Hold", close: "Warm / hit", some: "CRC fail",
  none: "Under", strong: "Lost / over", unread: "Poison"};
function huntChartWidth(id) {
  // drawn at the size it is shown, so a wide screen gets a wider chart and not
  // bigger lettering; rounded so a scrollbar does not cause a redraw
  const el = document.getElementById(id);
  if (!el || !el.clientWidth) return 900;
  const cs = getComputedStyle(el);
  const w = el.clientWidth - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight) - 26;
  return Math.max(220, Math.round(w / 20) * 20);
}
function huntFit(holder, body, redraw) {
  // Redraw a finished hunt's chart too when the window, zoom or layout changes.
  // Only a real change of chart width redraws, so this cannot loop.
  const el = document.getElementById(holder);
  if (!el || !window.ResizeObserver) return;
  let timer = 0;
  new ResizeObserver(() => {
    clearTimeout(timer);
    timer = setTimeout(() => {
      const box = document.getElementById(body), svg = box && box.querySelector(".hchart svg");
      if (svg && box.clientWidth && svg.viewBox.baseVal.width !== huntChartWidth(body)) redraw();
    }, 150);
  }).observe(el);
}
function huntBoard(c, tech, width) {
  // One picture of a hunt for both modes. Everything comes from the shots the
  // server recorded; a value nobody measured is left out, never filled in.
  const st = (c || {}).stats || {}, p = (c || {}).params || {};
  const shots = st.shots || [], n = st.attempts || 0;
  const kind = sh => HUNT_KIND_OF[sh.outcome] || "none";
  const nameOf = sh => tech ? (HUNT_TECH[sh.outcome] || sh.outcome) : HUNT_KINDS.find(x => x[0] === kind(sh))[1];
  const num = v => typeof v === "number" && isFinite(v);
  const count = {};
  shots.forEach(sh => { count[kind(sh)] = (count[kind(sh)] || 0) + 1; });
  count.unread = Math.max(count.unread || 0, st.poisoned || 0);
  const deg = t => (t / 10).toFixed(1) + " °C";
  const temps = shots.filter(sh => num(sh.temp)), hasTemp = temps.length > 0;
  const hasTrough = shots.some(sh => num(sh.trough));
  const win = shots.filter(sh => kind(sh) === "open").pop();
  // the voltage with the most close shots
  const at = {};
  shots.forEach(sh => { if (kind(sh) === "close") at[sh.v] = (at[sh.v] || 0) + 1; });
  const best = Object.keys(at).sort((a, b) => at[b] - at[a])[0];
  const rate = c.elapsed_s > 10 ? Math.round(n * 60 / c.elapsed_s) : 0;
  const more = st.boot && c.running
    ? Math.max(0, Math.min((p.max_attempts || 0) - n, st.boot.max_shots - st.boot.shots)) : null;
  const vs = shots.map(sh => sh.v).filter(num);
  const tile = (k, v, sub, cls) => `<div class="htile"><div class="k">${k}</div><div class="v ${cls || ""}">${esc(v)}</div><div class="s">${esc(sub)}</div></div>`;
  let trend = "no reading yet";
  if (hasTemp) {
    const last = temps[temps.length - 1].temp, d = last - temps[Math.max(0, temps.length - 15)].temp;
    trend = "approximate, " + (d > 5 ? "rising" : d < -5 ? "falling" : "steady");
  }
  const tiles = tile(tech ? "Attempts" : "Shots fired", String(n),
      more !== null ? "about " + more + " more before it stops" : "in this hunt") +
    tile(c.running ? "Running for" : "Ran for", huntTime(c.elapsed_s), rate ? "about " + rate + " shots a minute" : "") +
    tile(tech ? "Holds" : "Window", win ? (tech ? String(count.open) : "Open") : (tech ? "0" : "Not yet"),
      win ? "at " + win.v + " mV" : "stops when it opens", win ? "hv-ok" : "") +
    tile(tech ? "Warm / hit" : "Close shots", String(count.close || 0),
      best ? "most at " + best + " mV" : "none so far", count.close ? "hv-acc" : "") +
    tile(tech ? "Lost shots" : "Too strong", String(count.strong || 0),
      tech ? ((count.none || 0) + (count.some || 0)) + " no-effect" : "card dropped out, then came back", count.strong ? "hv-warn" : "") +
    tile(tech ? "Poisons" : "No reading", String(count.unread || 0),
      !tech ? "the card gave no usable answer" : vs.length ? "v_dip " + Math.min(...vs) + "–" + Math.max(...vs) + " mV" : "", count.unread ? "hv-bad" : "") +
    tile("Temperature", hasTemp ? deg(temps[temps.length - 1].temp) : "—", trend);

  // chart: the newest shots, in the order they were fired
  const pts = shots.filter(sh => num(sh.v)).slice(-80);
  let svg = "", legend = "";
  if (pts.length) {
    const W = width || 900, H = W < 600 ? 210 : W < 1100 ? 230 : 280;
    const l = 40, r = 44, t = 16, b = 24, pw = W - l - r, ph = H - t - b;
    const ys = pts.map(sh => sh.v).concat(pts.map(sh => sh.trough).filter(num));
    let lo = Math.min(...ys), hi = Math.max(...ys);
    const pad = Math.max(8, Math.round((hi - lo) * .14)); lo -= pad; hi += pad;
    const X = i => pts.length === 1 ? l + pw / 2 : l + i / (pts.length - 1) * pw;
    const Y = v => t + ph - (v - lo) / (hi - lo) * ph;
    const path = f => pts.map((sh, i) => num(f(sh)) ? X(i).toFixed(1) + "," + Y(f(sh)).toFixed(1) : null).filter(Boolean).join(" ");
    const txt = (x, y, s, a, cls) => `<text x="${x}" y="${y}" text-anchor="${a}" class="${cls || ""}">${esc(s)}</text>`;
    for (let g = 0; g < 4; g++) {
      const y = t + g / 3 * ph;
      svg += `<line x1="${l}" x2="${W - r}" y1="${y}" y2="${y}" class="hc-grid"/>` + txt(l - 6, y + 3.5, Math.round(hi - g / 3 * (hi - lo)), "end");
    }
    const line = path(sh => sh.v);
    svg += `<polygon points="${X(0)},${t + ph} ${line} ${X(pts.length - 1)},${t + ph}" class="hc-area"/><polyline points="${line}" class="hc-sent"/>`;
    if (hasTrough) svg += `<polyline points="${path(sh => sh.trough)}" class="hc-meas"/>`;
    const tp = pts.filter(sh => num(sh.temp)).map(sh => sh.temp);
    if (tp.length > 1) {
      let a = Math.min(...tp), z = Math.max(...tp);
      if (z - a < 20) { const m = (z + a) / 2; a = m - 10; z = m + 10; }
      svg += `<polyline class="hc-temp" points="${pts.map((sh, i) => num(sh.temp) ? X(i).toFixed(1) + "," + (t + ph - (sh.temp - a) / (z - a) * ph).toFixed(1) : null).filter(Boolean).join(" ")}"/>` +
        txt(W - r + 5, t + 4, Math.round(z / 10) + "°", "start", "hc-tl") + txt(W - r + 5, t + ph + 3, Math.round(a / 10) + "°", "start", "hc-tl");
    }
    pts.forEach((sh, i) => {
      const k = kind(sh), x = X(i).toFixed(1), y = Y(sh.v).toFixed(1);
      if (k === "open") svg += `<circle cx="${x}" cy="${y}" r="9" class="hc-ring"/>` + txt(Math.min(W - r - 18, Math.max(l + 18, x)), Math.max(t + 9, y - 13), tech ? "HOLD" : "OPEN", "middle", "hc-open");
      svg += `<circle cx="${x}" cy="${y}" r="${k === "open" ? 5 : k === "none" ? 3 : 4}" class="hd-${k}"><title>Shot ${esc(sh.n)}: ${esc(nameOf(sh))}, ${esc(sh.v)} mV</title></circle>`;
    });
    svg += txt(l, H - 6, "Shot " + pts[0].n, "start") + txt(W - r, H - 6, "Shot " + pts[pts.length - 1].n, "end");
    svg = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Voltage sent and result of the latest ${pts.length} shots">${svg}</svg>`;
    legend = `<span><i class="hl hl-sent"></i>${tech ? "Commanded v_dip (not measured)" : "Voltage sent to the card"}</span>` +
      (hasTrough ? `<span><i class="hl hl-meas"></i>${tech ? "Measured trough" : "Lowest voltage measured"}</span>` : "") +
      (tp.length > 1 ? `<span><i class="hl hl-temp"></i>Temperature</span>` : "") +
      HUNT_KINDS.filter(k => count[k[0]]).map(k => `<span title="${esc(k[2])}"><i class="hk hk-${k[0]}"></i>${tech ? HUNT_TECH_KIND[k[0]] : k[1]}</span>`).join("");
  }
  const why = sh => (HUNT_WHY[sh.phase] || ["—", sh.phase || "—"])[tech ? 1 : 0];
  const table = !shots.length ? "" : `<table class="htable"><thead><tr><th>Shot</th><th>Time</th><th>${tech ? "Phase" : "What it tried"}</th><th>Voltage</th>` +
    `<th>Width</th><th>Delay</th>${hasTrough ? "<th>Measured</th>" : ""}${hasTemp ? "<th>Temp</th>" : ""}<th>Result</th>${tech ? "<th>Notes</th>" : ""}</tr></thead><tbody>` +
    shots.slice(-60).reverse().map(sh => `<tr><td>${esc(sh.n)}</td><td>${esc(sh.t || "—")}</td><td class="hw">${esc(why(sh))}</td><td>${esc(sh.v)} mV</td>` +
      `<td>${esc(sh.pw)} µs</td><td>${esc(sh.delay)} µs</td>${hasTrough ? `<td>${num(sh.trough) ? esc(sh.trough) + " mV" : "—"}</td>` : ""}` +
      `${hasTemp ? `<td>${num(sh.temp) ? deg(sh.temp) : "—"}</td>` : ""}<td><span class="hb hb-${kind(sh)}">${esc(nameOf(sh))}</span></td>` +
      (tech ? `<td>${num(sh.crc) ? "DSOV=" + esc(sh.dsov) + " CRC=0x" + sh.crc.toString(16) : sh.outcome === "poisoned" ? "fuse controller 0xBADF" : sh.outcome === "lost" ? "link down" : "—"}${sh.pulses === 1 ? " · 1 pulse" : ""}</td>` : "") + `</tr>`).join("") + `</tbody></table>`;
  return {tiles, svg, legend, table, points: pts.length, measured: hasTrough};
}
function huntBoardHtml(c) {
  const b = huntBoard(c, false, huntChartWidth("s3-body"));
  return `<div class="hboard"><div class="htiles">${b.tiles}</div>` +
    (b.svg ? `<div class="hchart"><div class="hchead"><b>Voltage and result of each shot</b><div class="hlegend">${b.legend}</div></div>${b.svg}</div>` : "") +
    (b.table ? `<div class="hscroll" id="hunt-shots" tabindex="0" aria-label="Latest shots">${b.table}</div>` : "") + `</div>`;
}
function huntProgress() {
  // drawn only from the /api/glitch/status answer the guide already polls
  const c = G.campaign || {}, st = c.stats || {}, p = c.params || {};
  const shots = st.shots || [], n = st.attempts || 0;
  const kind = sh => HUNT_KIND_OF[sh.outcome] || "none";
  const recent = shots.slice(-20), near = recent.filter(sh => kind(sh) === "close").length;
  const strong = recent.filter(sh => kind(sh) === "strong").length;
  const unfired = (st.nack || 0) + (st.no_dip || 0);
  let now;
  if (huntStalled())
    now = `<b class="warn">No new shot for a while.</b> The card may be reconnecting. If this lasts more than a few minutes, stop the hunt and download the Support bundle.`;
  else if (unfired >= 5 && unfired * 2 > n)
    now = `<b class="warn">Most shots are not reaching the card.</b> Stop the hunt and check the wires between the Pico and the card.`;
  else if (recent.length >= 20 && strong >= 18)
    now = `<b class="warn">Almost every recent shot was too strong.</b> The search is trying gentler ones. If this does not change after a few minutes, stop the hunt.`;
  else if (recent.length < 8)
    now = `<b>Taking the first shots</b> to see how this card reacts.`;
  else if (st.method === "known")
    now = `<b>Repeating what worked before.</b> These settings opened this card last time.`;
  else if (st.method === "short")
    now = `<b>Trying short single pulses.</b> Another user reported that these open difficult cards. They need a longer rest, so shots are slower for a while.`;
  else if (near)
    now = `<b>Working normally.</b> ${near} of the last ${recent.length} shots came close.` +
      (p.adaptive ? ` The search uses each result to choose the next shot.` : ``);
  else
    now = `<b>Working normally.</b> Nothing close in the last ${recent.length} shots, so the search is trying other timings.`;
  let h = `<div class="hnow">${now}</div>`;

  h += huntBoardHtml(c);
  h += `<div class="note">The hunt stops by itself when the window opens. That comes down to luck, so there is no reliable time left: it can take a few shots or many hundreds. Keep this computer switched on.</div>`;
  h += `<details class="note" id="hunt-more"${G.huntMore ? " open" : ""}><summary>What the results mean</summary>` +
    HUNT_KINDS.map(k => `<div><i class="hk hk-${k[0]}"></i><b>${k[1]}:</b> ${k[2]}.</div>`).join("") +
    `<div><a class="glink" href="#" data-gact="advhunt">Technical view in Advanced →</a></div></details>`;
  return h;
}
// task-114b F5 (111 fix #4): the disputed-word census of a compiled
// plan. Pure function of the plan payload (records[] carry
// chain/block/feature) so the suite can exercise BOTH states without a
// physically block-27-defective card. Block 26 never appears here — it
// is ALLSPARK-documented and stays in the recommended class un-gated.
function burnGateDisputed(p) {
  p = p || dsPlan();
  if (!p || !Array.isArray(p.records)) return [];
  const hit = p.records.filter(r => featHas(r.feature, "sms") &&
                                    r.chain === 1 && r.block === 27);
  return hit.length
    ? ["chain 1 block 27 (GPC5 RECONFIG per the planner — " +
"'no catalog field' per the verified recipe)"] : [];
}
// Either deliberate ack (scarce budget / disputed word) keeps the
// typed-BURN input inert until checked; a single listener per checkbox
// must never undo the other's lock.
function burnGateLocked() {
  const scarce = document.getElementById("bg-scarce").style.display !== "none";
  const disputed = document.getElementById("bg-disputed").style.display !== "none";
  return (scarce && !document.getElementById("bg-ack").checked) ||
         (disputed && !document.getElementById("bg-ackd").checked);
}
function openBurnGate() {
  document.getElementById("burngate").classList.add("open");
  document.getElementById("bg-hint").style.display = "none";
  const i = document.getElementById("bg-phrase"); i.value = "";
  // 227b F10: lead with the PLAIN consequence — what changes permanently,
  // how many words/rows, which pass. burnQueue is this script's own state;
  // the census is a pure read, zero side effects.
  {
    const q = (typeof burnQueue !== "undefined" && Array.isArray(burnQueue)) ? burnQueue : [];
    const n = q.length;
    const rows = new Set(q.map(e => e && e.row).filter(r => r !== undefined && r !== null)).size;
    const sum = document.getElementById("bg-summary");
    if (sum) sum.textContent =
      "This permanently rewrites " + n + " queued fuse record" + (n === 1 ? "" : "s") +
      (rows ? " across " + rows + " row" + (rows === 1 ? "" : "s") + " on this card" : " on this card") +
      " — OTP words, one-way, burned together in ONE pass (direct → FF → IFF order). " +
      "There is no undo.";
  }
  // task 51: waste-prevention gate for scarce cards ONLY. The ack checkbox
  // is rebuilt UNCHECKED on every open and lives nowhere else — a revise-
  // clear, a reload, or a re-open all reset it by construction. This is
  // deliberate guide friction, not a server rule: the hard refusal for an
  // over-budget queue stays the server's budget guard (FR-1 honesty).
  const b = guideSlotBudget(), scarce = !!(b && b.tier === "scarce");
  const ack = document.getElementById("bg-ack");
  ack.checked = false;
  document.getElementById("bg-scarce").style.display = scarce ? "" : "none";
  if (b) document.getElementById("bg-acktext").textContent =
    `I understand this leaves only ${b.Y} slot${b.Y === 1 ? "" : "s"} for ALL ` +
    `future changes, including corrections — the slots never grow back.` +
    ` (Guide caution: the hard refusal is the server's budget guard; this` +
    ` checkbox is a deliberate second thought, not a new rule.)`;
  // task-114b F5: explicit undocumented/disputed acknowledgement — same
  // rebuilt-unchecked lifecycle; no ack, no typed BURN.
  const disp = burnGateDisputed();
  const ackd = document.getElementById("bg-ackd");
  ackd.checked = false;
  document.getElementById("bg-disputed").style.display =
    disp.length ? "" : "none";
  // 227b F10: the ack line is the plain consequence; the internal planner
  // notes (expert-deferred provenance argument) are demoted to the label's
  // title tooltip — outside users read consequences, not planner internals.
  const ackLabel = ackd.closest("label");
  if (disp.length) {
    document.getElementById("bg-ackdtext").textContent =
      "One of these rows also releases an extra lock on 2 cores in core " +
      "group 5. This row has been burned on other cards and they came back " +
      "working. Tick to include it.";
    if (ackLabel) ackLabel.title =
      "chain 1 block 27 — clears reconfig5 bit 0 (GPC5 TPC0, about 2 SMs)";
  } else if (ackLabel) ackLabel.title = "";
  i.disabled = burnGateLocked();
  if (i.disabled) { try { (disp.length ? ackd : ack).focus(); } catch (e) {} }
  else setTimeout(() => { try { i.focus(); } catch (e) {} }, 60);
}
function closeBurnGate() { document.getElementById("burngate").classList.remove("open"); window.__burnGateOrigin = null; }
async function burnGateFire() {
  // belt-braces (v2 MAJOR): even with the gate open, a stale selection can
  // never fire the arm — the §7 rule blocks the handler, not just the button
  // P4b: the IDENTITY pass composes its queue from the server's OWN
  // /api/rebrand/plan — its freshness proof is the checkFp that exact
  // queue just earned (queue_start re-validates it server-side); the
  // picker staleness guards below describe the FEATURE plan, not this pass
  const idPass = !!(G.a100 && G.a100.checked && G.a100.checked.ok &&
                    identityQueuedCount() >= 2);
  if (!idPass && (G.stalePlan || guidePlanChanged())) { closeBurnGate(); G.sig = ""; renderGuide(); return; }
  const v = document.getElementById("bg-phrase").value;
  if (v.trim().toUpperCase() !== "BURN") {   // the exact phrase, case-insensitive
    document.getElementById("bg-hint").style.display = ""; return;
  }
  // 227d F20: the typed gate also opens from the ADVANCED queue path
  // (bq-armburn). Mark the one-shot pass BEFORE closing (closeBurnGate
  // clears the origin), then hand off: advanced -> the queue_start handler
  // via __advGatePass; guide -> its own observer bookkeeping below.
  const advOrigin = window.__burnGateOrigin === "advanced";
  window.__burnGateOrigin = null;
  if (window.__burnGateClear) window.__burnGateClear();
  closeBurnGate();
  if (advOrigin) {
    if (window.__advGatePass) window.__advGatePass();
    return;
  }
  G.busyBurn = true; G.armRes = null; G.sig = ""; renderGuide();
  // the REAL burn trigger flow: one server call that runs the arm gate
  // and starts the burn campaign (button handler — all gates unchanged).
  let j;
  try {
    j = window.__guideArmBurn ? await window.__guideArmBurn()
                              : {error: "burn machinery unavailable — reload the page"};
  } catch (e) { j = {error: String(e)}; }
  G.busyBurn = false;
  G.armRes = (j && (j.error || j.started || j.cancelled)) ? j
             : {error: "burn flow returned no verdict — check the Glitch & Burn tab"};
  if (j && j.started) {
    G.burnN0 = (window.__guideQueueState ? window.__guideQueueState().n : 0);
    // P5 hygiene: mirror the marker to sessionStorage so a page reload after
    // a guide burn keeps the s5 attribution source (fixes the false-negative
    // locked-s5-after-reload); success semantics unchanged.
    try { sessionStorage.setItem("ga100.burnN0", String(G.burnN0)); } catch (e) {}
  }
  G.sig = ""; renderGuide();
}
function mountBurn(active) {   // RE-PARENT the real button + reason line (P2 strip pattern)
  // node references are captured the first time they EXIST (the Glitch
  // card is injected by the live-boot pass, after the first guide render)
  // and are the ONLY handles ever used: mount moves the SAVED elements
  // (appendChild re-parents a detached node from wherever it sits), never
  // a fresh getElementById. renderGuide parks the nodes back in the
  // Advanced pane BEFORE any #gsteps innerHTML rebuild and remounts them
  // in its finally arm, so no re-render — success or throw — can detach
  // or destroy the shared trigger. In Simple mode the native button rides
  // in the slot HIDDEN (display:none): it stays programmatically clickable
  // for __guideArmBurn, but the guide's #g-burn + typed-BURN gate is the
  // ONLY visible burn trigger (§9 "one typed gate", addendum §2.3).
  if (!G.burnEls) { G.burnEls = []; G.burnOrig = new Map(); }
  if (G.burnEls.length < 2)
    for (const id of ["bq-armburn", "bq-reason"])
      if (!G.burnEls.some(e => e.id === id)) {
        const el = document.getElementById(id);
        if (el) { G.burnEls.push(el); G.burnOrig.set(el, {p: el.parentElement, n: el.nextSibling}); }
      }
  const els = G.burnEls;
  if (active) {
    const slot = document.getElementById("g5slot"), rs = document.getElementById("g5reasonslot");
    for (const el of els) {
      if (el.id === "bq-armburn") el.style.display = "none";   // programmatic-only
      const host = el.id === "bq-reason" ? rs : slot;
      if (host && el.parentElement !== host) host.appendChild(el);
    }
  } else if (G.burnOrig) {
    for (const el of els) {
      const o = G.burnOrig.get(el);
      if (el.id === "bq-armburn") el.style.display = "";       // visible again in Advanced
      if (o && o.p && el.parentElement !== o.p)
        o.p.insertBefore(el, (o.n && o.n.parentElement === o.p) ? o.n : null);
    }
  }
}

function g3ResultBlock(s) {
  // honest faces for a refused/finished hunt; the raw server string always
  // stays available verbatim (spec §3 message shape; §3 Step 3 mock note)
  let h = "";
  if (G.huntErr) {
    const e = G.huntErr;
    if (/mock mode/.test(e))
      h += `<div style="margin-top:8px"><b class="warn">This is a demo (mock) console — the hunt runs on the real machine.</b></div>` +
        `<div>Nothing was started and nothing was changed on the card.</div>` +
        `<details class="note"><summary>Technical details</summary>` +
        `<pre class="mono" style="white-space:pre-wrap;margin:6px 0 0">${esc(e)}</pre></details>`;
    else if (/is bound/.test(e))
      h += `<div style="margin-top:8px"><b class="bad">The graphics driver grabbed the card, and the hunt would break it. Nothing started.</b></div>` +
        `<div>Nothing was changed.</div><div class="mbtnrow"><button class="btn go" data-gact="step2" type="button">Go back to step 2</button>${techRaw(e)}</div>`;
    else if (/pico|tty/i.test(e))
      h += `<div style="margin-top:8px"><b class="bad">The pico glitch device was not found — nothing started.</b></div>` +
        `<div>Nothing was changed on the card. Download the Support bundle (top bar) and ask — it carries the console state.</div>` + techRaw(e);
    else if (/already running/.test(e))
      h += `<div style="margin-top:8px"><b class="warn">A hunt is already running.</b></div><div>The live progress above is its own.</div>` + techRaw(e);
    else
      h += `<div style="margin-top:8px"><b class="bad">The hunt was refused — nothing started.</b></div><div>Nothing was changed.</div>` + techRaw(e);
  }
  const st = G.campaign || {};
  if (!s.running && !G.busyHunt && st.finished && (st.result || st.error) &&
      !(st.params && st.params.mode === "burn")) {
    h += `<div style="margin-top:8px"><b>${st.result === "goldilocks"
      ? `<span class="ok">Window found.</span>` : `The hunt ended without a window.`}</b> ` +
      (st.result === "goldilocks"
        ? "The Goldilocks window is the timing window where the glitch lands; the chain is the proven sequence that keeps it open — nothing permanent was written."
        : st.result === "boot-budget"
          ? "The card has had as many shots as is useful since it was last powered on. Nothing was written. Do a cold restart, then start the hunt again."
          : "Nothing was written; start the hunt again any time.") + `</div>` +
      (st.error ? techRaw(st.error) : ``) +
      (((st.stats || {}).shots || []).length ? huntBoardHtml(st) : ``);
  }
  return h;
}
function g4CheckBlock() {
  if (!G.checkRes) return ``;
  const r = G.checkRes;
  if (r.error) return `<div style="margin-top:8px"><b class="bad">The plan was refused — nothing was queued.</b></div>` +
    `<div>Nothing was changed on the card. Adjust the selection and run Check the plan again.</div>` + techRaw(r.error);
  const chk = r.check || {};
  if (chk.error) return `<div style="margin-top:8px"><b class="bad">The server refused this queue.</b></div>` +
    `<div>Nothing was changed — fix the selection and run Check the plan again.</div>` + techRaw(chk.error);
  // one verdict at a time: a pass that ran out or no longer matches the plan
  // is reported by guidePlanStaleFace alone
  if (chk.ok && guidePlanStaleFace()) return ``;
  if (chk.ok) return `<div style="margin-top:8px"><b class="ok">Check passed — ${chk.count} record(s) verified safe by the server. Continue to step 4.</b></div>` +
    `<div class="note">This check is good for ${Math.round((chk.fresh_s || 300) / 60)} minutes. If it runs out or you change the plan, check it again before burning.</div>`;
  return ``;
}
function guidePlanStaleFace() {
  // §7 mandated copy — selection change = queue edit = re-check, shown on
  // the plan face, never discovered only at burn time
  if (guidePlanChanged() || G.stalePlan)
    return `<div class="warn" style="margin-top:8px"><b>Your plan changed — run Check the plan again.</b></div>`;
  if (guidePlanStale())
    return `<div class="warn" style="margin-top:8px"><b>This check has run out — run Check the plan again.</b></div>` +
      `<div class="note">Your plan has not changed. A check only counts for ${guideCheckMin()} minutes, so that a burn always starts from a recent read of the card.</div>`;
  return ``;
}

// ---- task 37: the uniform card-less WAITING face (doctrine: card-less =
// waiting, never done, never actionable-without-card). One signal: s.noCard
// (the #cardless banner, self-healing via /api/live — never boot-cached).
// No done badge, no state tag, no action affordance: Rescan stays exactly
// where it lives today (step-1 face / status strip). The server's own
// card-less reason is quoted verbatim from the live pill (never invented).
function guideWaitingFace(s) {
  return `<div><b class="warn">Waiting for hardware — insert the GA100 card, ` +
    `then Rescan.</b></div>` +
    `<div class="note">${esc(s.liveMsg || "no GA100 present on this host")}</div>`;
}

// ---- the registry ----
const GUIDE = [
  { id: "s1", title: "Meet your card",
    // task 43: always revivable — a re-read clears nothing, later steps
    // re-read fresh; no confirm needed (the button title says so).
    revise: "revisecard",
    reviseTip: "Reads the card again — nothing you did later is undone. If the numbers change, the plan step will ask you to re-check it.",
    derive(s) {
      // Advance when a dump exists for the selected card's SERIAL and the
      // three numbers rendered — no readable serial (mock, or bound card)
      // can self-certify, so the step shows its result but stays current.
      return (s.rows > 0 && s.totals.have_data && !s.running && !s.noCard &&
              !s.paused && !s.saved && s.serial) ? "done" : "current";
    },
    result(s) {
      const t = s.totals;
      return `<span class="mono">Processor cores: ${t.sm_now} on now, up to ${t.sm_max}` +
        ` possible — ${t.sm_recoverable} still to unlock</span> — card ` +
        `${esc(s.serial)} <a class="glink" href="#" data-gact="rawdump">` +
        `See the raw fuse dump →</a><span id="g1n" class="g1n"></span>`;
    },
    render(el, s) {
      const t = s.totals;
      if (s.noCard) {
        el.innerHTML = `<div><b class="bad">No GA100 card was found on this machine.</b></div>` +
          `<div>Nothing has been changed.</div>` +
          `<div class="mbtnrow"><button class="btn" data-gact="rescan" type="button">Rescan</button></div>` +
          `<details class="note"><summary>Power &amp; cable checklist</summary>` +
          `<div class="note" style="margin-top:4px">Card fully seated in the slot · ` +
          `both PCIe power cables firm · PSU on and switched · riser/adapter ` +
          `seated · machine powered on with the console booting.</div></details>`;
        return;
      }
      if (s.paused) {
        el.innerHTML = `<div><b class="warn">The graphics driver currently owns the card,</b> ` +
          `so live fuse reads are paused.</div>` +
          `<div>Nothing has been changed — while the driver is bound the console must not poke the card directly.` +
          glq("gl-driver", "Driver bound / unbound?") + `</div>` +
          `<div class="mbtnrow"><button class="btn go" data-gact="step2" type="button">Go to step 2 — free the card</button></div>` +
          techRaw("live pill: " + s.liveMsg);   // pill message surfaced verbatim
        return;
      }
      if (s.running) {
        el.innerHTML = `<div><b>A hunt is running.</b></div>` +
          `<div>Nothing was changed here; a full dump mid-campaign would disturb the hunt (the server refuses it).</div>` +
          `<div>We'll read the card after it ends — the live status above shows when.</div>`;
        return;
      }
      if (s.saved) {
        el.innerHTML = `<div><b>The screen is showing a saved dump,</b> not the card that is in the slot right now.</div>` +
          `<div>Nothing has been changed.</div>` +
          `<div class="mbtnrow"><button class="btn" data-gact="rescan" type="button">Read the card that is present</button></div>`;
        return;
      }
      if (s.rows > 0 && t.have_data) {
        el.innerHTML = `<div><b>SM now</b>: ${t.sm_now}${glq("gl-sm", "What is an SM?")} · ` +
          `<b>Fuse ceiling</b>: ${t.sm_max} — the most this card can ever run · ` +
          `<b>Unlock headroom</b>: ${t.sm_recoverable} cores you can win back` +
          glq("gl-headroom", "What is headroom?") + `</div>` +
          `<div class="note">Card <b>${esc(s.serial || "?")}</b> · ` +
          `${esc(D.chip ? String(D.chip).slice(0, 12) + "…" : "chip witness: none")} · ` +
          `${esc(s.bdf || "?")} — ` +
          `dumped ${esc(s.started || "?")}; the page keeps refreshing this as it polls.</div>` +
          (s.serial ? "" :
            `<div class="note">The card's serial is not readable right now, so this scan ` +
            `cannot be matched to the card yet — the step completes once the serial confirms.</div>`) +
          `<div class="mbtnrow"><a class="glink" href="#" data-gl="gl-headroom">What is my card's ceiling?</a>` +
          `<a class="glink" href="#" data-gact="rawdump">See the raw fuse dump →</a></div>` +
          `<div class="g1n" id="g1n"></div>`;
        g1native();
        return;
      }
      el.innerHTML = `<div>One read-only pass over the card — nothing gets written.</div>` +
        `<div class="g1n" id="g1n"></div>`;
      g1native();
    } },
  { id: "s2", title: "Free the card",
    preview: "Driver unbound and stays unbound — every hunt attempt rewrites PCI BAR0, and that corrupts a running driver.",
    // task 43: re-attaching the driver is reversible while nothing is
    // burned; after the first verified burn the guide KEEPS this step
    // done (policy — the remaining queue needs a free card; the Advanced
    // Drivers tab route stays open and the guide never claims to undo a
    // burn either way).
    revise: "revisedriver",
    reviseGate(s) { return !guideBurnsHappened(s); },
    lockDone(s) { return guideBurnsHappened(s); },
    lockWhy: "fuses written — keep the card free",
    derive(s) {
      if (s.noCard) return "waiting";   // task 37: driver_state is vacuously
      if (s.busy) return "inprogress";  // "free" when the device doesn't exist
      if (!s.driver) return "locked";
      return (s.driver.bound || (s.driver.loaded || []).length) ? "current" : "done";
    },
    result(s) {
      return `<b class="ok">Already free</b> — no graphics driver controls the card` +
        (s.driver.blacklist_active
          ? ` · the driver is deliberately held back and stays held back after a restart`
          : ` · <span class="warn">nothing holds the driver back — it can load again at boot</span>`) +
        ` <a class="glink" href="#" data-gl="gl-driver">Driver bound / unbound?</a>` +
        (guideBurnsHappened(s)
          ? `<div class="note">Fuses written — the guide keeps this step done ` +
            `because your remaining work needs the card free. You can always ` +
            `re-attach the driver from the Advanced Drivers tab; the guide ` +
            `can't undo a burn either way.</div>` : ``);
    },
    render(el, s) {
      if (s.busy) {
        el.innerHTML = `<div class="warn">Working on the driver… This can take a few minutes. Do not restart the computer yet.</div>`;
        return;
      }
      const who = esc(s.driver.bound || (s.driver.loaded || []).join(" "));
      el.innerHTML = `<div><b class="bad">Driver '${who}' is bound.</b></div>` +
        `<div>Every hunt attempt rewrites PCI BAR0 and that corrupts a running driver — nothing can start while it is bound.` +
        glq("gl-driver", "Driver bound / unbound?") + `</div>` +
        `<div class="mbtnrow"><button class="btn go" data-gact="unload" type="button">Unload the driver</button>` +
        `<label class="gcheck"><input type="checkbox" id="g2-bl"` +
        (G.blacklistOn ? ` checked` : ``) +
        `>Keep it off after a restart (blacklist)</label></div>` +
        `<div class="note">Why: if the driver loads again at boot, the unlock steps refuse to run and you'd restart the whole guide. Alternative cost: you must unload by hand after every reboot.</div>` +
        g2opBlock();
    } },
  /* ============ P3 shipped: steps 3–5 (task 43: plan is Step 3, the
     glitch/verify step Step 4 — same ids, bodies moved verbatim) ====== */
  { id: "s4", title: "Plan the permanent changes",
    preview: "Pick what your card should become — every number recomputed from this card's own defect masks, checked by the server before anything is armed. Still zero writes.",
    // task 43 Revise doctrine: pre-first-burn the whole plan is client-
    // reversible (Revise clears ONLY the picker-queued rows + resets the
    // selection); post-first-burn the GUIDE locks it by policy — the
    // server would not refuse a re-plan, taking back what is already
    // written is what the lock protects (queue continuation unaffected).
    revise: "reviseplan",
    lockedFace(s) {
      if (!guideBurnsHappened(s)) return "";
      return `<div><b class="bad">Fuses written — Step 3 can't be revised:</b> ` +
        `this exact queue and burn order were checked against what is already ` +
        `permanent. The guide locks the plan once fuses are written — it is ` +
        `the guide's rule, not a server refusal.</div>` +
        `<div class="note">Here's what you can still do: burn the remaining ` +
        `queue (Step 5 — verified changes stay permanent, the rest are simply ` +
        `still queued), run the cold restart + receipt (Step 6), and after a ` +
        `cold restart lets you plan another burn. Adding is still possible; ` +
        `taking back is not.</div>` +
        `<div class="mbtnrow"><a class="glink" href="#" data-gact="step5">Continue to the burn step →</a></div>`;
    },
    badge(s) { return passPending() ? "NEXT BURN" : ""; },
    derive(s) {
      if (s.noCard) return "waiting";   // task 37: no plan without hardware
      if (s.busyCheck) return "inprogress";
      if (!s.rows || !s.driver || s.driver.bound || (s.driver.loaded || []).length) return "locked";
      // task 43: once ANY verified burn is attributed to this card the
      // plan locks (UI policy) — a PASS 2 pending selection re-opens it.
      if (guideBurnsHappened(s) && !passPending()) return "locked";
      // Green only while the server pass is still fresh AND the selection
      // still matches the checked plan — §3: surface the need to re-check
      // BEFORE burn time, not only in the burn-time guard refusal.
      if (s.queueChecked && s.queueN && !guidePlanStale() && !guidePlanChanged())
        return "done";   // check passed for the current fingerprint
      // With a hunt running or the window open, the burn step asks for the
      // new check; this step must not reopen above the reader.
      if ((s.winOpen || s.running) && guideCheckRanOut(s)) return "done";
      return "current";
    },
    result(s) {
      if (guideCheckRanOut(s))
        return `<b>Plan ready</b> — ${s.queueN} changes waiting. The check has run out; ` +
          (s.winOpen ? `check again in step 5 before you burn.` : `you will check again in step 5 once the window opens.`);
      return `<b class="ok">Plan checked</b> — ${s.queueN} changes waiting, all verified-safe by the server for ${Math.round(G.checkFresh / 60)} min. ` +
        `<span class="note">Changing the selection or the queue requires “Check the plan” again.</span>`;
    },
    render(el, s) {
      if (s.busyCheck) { el.innerHTML = `<div class="warn">Compiling the plan and asking the server to check it…</div>`; return; }
      ensureInventory();
      if (!G.inv) {
        const busy = G.invErr && busyHoldError(G.invErr) && !G.invGiveUp;
        el.innerHTML = `<div>${G.invBusy || busy
          ? "Reading the card's feature inventory (read-only)… " + (busy ? "the card is busy — we retry in a few seconds." : "")
          : `<b class="warn">The feature inventory could not be read — no plan was made.</b>`}</div>` +
          (G.invGiveUp ? `<div class="note">We stopped retrying after five tries — the card was still busy. Nothing has been changed; press Try again when the other operation has finished.</div>` : ``) +
          (/PCI BAR addresses/.test(G.invErr || "") ? `<div>The hunt's resets left some of the card's PCI addresses blank, so the card cannot be read safely. A cold restart fixes this, but it closes the window and you will need to hunt again.</div>` : ``) +
          (G.invErr ? `<div>Nothing has been changed.</div><div class="mbtnrow"><button class="btn" data-gact="invrefresh" type="button">Try again</button>${techRaw(G.invErr)}</div>` : ``);
        return;
      }
      // task 226 F2 (was: capture-harness bug 1): a FRESH picker load used
      // to auto-fire the first /api/ff/plan through the debounced path.
      // That is page-presence planning — 225-F2 caught it POSTing on mere
      // navigation, and on the live card the route performs a real BAR0
      // fuse capture. The trigger is GONE: the budget face now offers an
      // explicit Recompute control until the user asks for a plan.
      // picker cards: every inventory entry — task 202 returned devid to
      // the list (the owner wants the DEVID pair selectable in Simple
      // mode like every other feature; the identity stage rides its own
      // consent at the tick). Task 217 (owner ruling): the healthy
      // shared-word engines collapse into ONE card (guideCardList) —
      // merge only healthy members; a blocked engine stays its own card
      // so its refusal is unmissable. The count chip below divides by
      // cards.length — never a hard-coded feature count — and counts
      // CARDS, not members.
      const cards = guideCardList();
      const N = G.inv.free_rows;
      const p = G.plan && !G.planErr ? G.plan : null;
      const bud = guideSlotBudget();
      ensureFFLayout();   // zone numbers arrive once, then every face is local
      const budget2 = window.__fuseBrowsing
        ? `<span class="note"><b class="warn">paused: browsing saved dump</b> — the burn planner follows the view; press Back to current to resume.</span>`
        : G.planBusy
        ? `<span class="note">The card is busy — another fuse operation holds the lock. Nothing was changed. <button class="btn" data-gact="planrefresh" type="button">Recompute plan</button></span>`
        : G.planErr
        ? `<span class="gbleft-bad">${esc(planErrText(G.planErr))}</span>`
        : bud ? `<b class="gtier-${bud.tier}">${esc(GTIER_TIP[bud.tier])}</b> ` +
              guideBurnSpaceLine(bud) +
              (bud.tier === "scarce"
                ? ` <span class="note">A card running out of space deserves a second thought — the burn gate will ask you to confirm what little stays.</span>`
                : ``)
        : p ? `Your selection: ${p.summary.rows_consumed} slots total.`
        : G.sel.length ? (guidePlanSel().length
             ? (G.planPending
                ? "Planning your selection…"
                : `Your selection is saved — no plan is shown until you ask for one. ` +
                  `<button class="btn" data-gact="planrefresh" type="button">Recompute plan</button>`)
             : "Planning your selection…")
        : "Nothing selected — tick at least one feature.";
      // P42: the preset row sits at the TOP of s4, above the cards. Chip
      // state is DERIVED (guidePresetActive) — nothing new is persisted;
      // the count chip copies the Advanced plan-summary wording.
      const presetK = guidePresetActive();
      // task 217: the count chip counts CARDS, not members — the
      // collapsed engines card is ONE card: it counts as selected only
      // when its whole decision is expressed (every merged member key in
      // G.sel); the member keys stay the plan's single source of truth.
      const selN = cards.filter(c => c.collapsed
        ? c.members.every(n => G.sel.includes(n))
        : G.sel.includes(c.f.name)).length;
      el.innerHTML =
        `<div>Choose what to unlock. Every value comes from this card's own readings, and unsafe changes are refused.</div>` +
        `<div class="gpreset-row" role="group" aria-label="Selection preset">` +
        `<button class="gpreset-chip" type="button" data-gact="presetrec" aria-pressed="${presetK === "recommended"}">Minimal</button>` +
        `<button class="gpreset-chip" type="button" data-gact="presetfull" aria-pressed="${presetK === "full"}">Full unlock</button>` +
        `</div>` +
        (presetK === "full"
          ? `<div class="note" id="gpreset-note">${esc(FULLPRESET_SUMMARY)}</div>` : ``) +
        // task 209: the Full-preset consent-decline note — rendered while
        // the selection actually lacks devid (self-healing: ticking the
        // card individually clears the face without touching the tick
        // path; the next preset apply clears the flag itself).
        (G.presetNote && !G.sel.includes("devid")
          ? `<div class="note" id="gpreset-declined">${esc(G.presetNote)}</div>` : ``) +
        (window.__fuseBrowsing
          ? `<div class="note" id="gbrowse-paused"><b class="warn">⏸ paused: browsing saved dump</b> — the burn plan below follows the card you are viewing; press Back to current first (arming/burning is disabled while browsing).</div>`
          : ``) +
        `<div class="gplan"><div class="gplan-list">` + gcGroupsHtml(cards) +
        `<details class="gptech"${G.techOpen ? " open" : ``}><summary>Burn list and technical details</summary>` +
        (p ? gFullBurnReview(p) : `<div class="note">The burn list appears here once a plan is made.</div>`) +
        (p && selN ? `<div class="note" id="gslotsplit">Your selection: ` +
          `${p.summary.rows_consumed} slots total. The server plans the whole ` +
          `selection as ONE merged record set — features can share the field a ` +
          `row changes — so it keeps no per-feature row counts and the console ` +
          `shows the honest aggregate instead of inventing per-card numbers.</div>` : ``) +
        guideBurnSpaceTruth() + `</details></div>` +
        `<aside class="gplan-sum" aria-label="Your plan"><div class="gsum-h">Your plan</div>` +
        `<div class="gsum-row"><span>Features</span><b id="gcsel-count">${selN} of ${cards.length} selected</b></div>` +
        (p ? `<div class="gsum-row"><span>Rows to burn</span><b>${gPlanRows(p)}</b></div>` : ``) +
        `<div class="gsum-row"><span>Free slots on this card</span><b>${N}</b></div>` +
        (bud ? `<progress class="gsum-bar" max="${bud.N}" value="${bud.X}" aria-label="Free slots this plan uses"></progress>` : ``) +
        `<div class="gbudget"><span id="gbudget2">${budget2}</span></div>` +
        (passPending() ? `<span class="gphase-badge">More features ticked — they need another burn session</span>` : ``) +
        `<button class="btn go gprimary" data-gact="checkplan" type="button">Check the plan</button>` +
        `<div class="note">Read-only: a successful check unlocks arming for exactly this list. Nothing burns until you type BURN.</div>` +
        g4CheckBlock() + guidePlanStaleFace() +
        `<div style="margin-top:12px"><a class="glink" href="#" data-gact="invrefresh">Re-read the card</a></div>` +
        `</aside></div>`;
    } },
  { id: "s3", title: "Find the golden window",
    preview: "Verify before you commit: we glitch-test the unlock first, so you see the features working before any fuse changes. Nothing permanent happens in this step; worst case is the card restarts.",
    // task 43: this step is NEVER locked — permanence lives in the burn
    // step. Revise rides the existing stop-hunt / revert-VRM controls.
    revise: "revisehunt",
    badge(s) { return s.winOpen ? "" : passPending() ? "NEXT BURN" : ""; },
    derive(s) {
      if (s.noCard) return "waiting";   // task 37: the hunt needs hardware
      if (s.busyHunt || s.running) return "inprogress";
      if (s.winOpen) return "done";
      if (!s.driver) return "locked";
      return "current";   // face shows the honest block face when the driver is back
    },
    result(s) {
      return `<b class="ok">Window is OPEN</b> — continue to the burn below when you are ready.` +
        `<div><b class="warn">Caution:</b> the window can close without warning, so do not leave it longer than you need to. If it closes, run the hunt again.</div>` +
        `<div class="note">Nothing was written to open this window — during the burn the console opens the tested safe window again whenever it's needed (any fuse change outside that window is rejected by design), so 'Revise this step' here only ever stops the hunt or releases the window. Hunt attempts already spent don't come back.</div>` +
        ((((G.campaign || {}).stats || {}).shots || []).length ? huntBoardHtml(G.campaign) : ``);
    },
    render(el, s) {
      if (s.running) {
        el.innerHTML =
          (s.burnRunning
            ? (((G.campaign.stats || {}).burned || []).length
              ? `<div><b class="ok">The window is open and the burn is running.</b> Do not restart or unplug this computer. Progress is in the next step.</div>`
              : `<div><b class="ok">Opening the window for your burn.</b> The burn starts by itself as soon as it opens.</div>`)
            : `<div><b class="ok">The hunt is running.</b> The console sends the card very short power dips until its lock opens. Nothing permanent is being written.</div>`) +
          huntProgress() +
          (s.winOpen ? `<div class="warn">The window is open, but it can close without warning. Stop the hunt and continue to the burn.</div>` : ``) +
          `<div class="mbtnrow"><button class="btn" data-gact="huntstop" type="button">■ Stop the hunt</button></div>`;
        return;
      }
      if (s.busyHunt) { el.innerHTML = `<div class="warn">Starting the hunt…</div>`; return; }
      if (s.driver && (s.driver.bound || (s.driver.loaded || []).length)) {
        // server refuses: driver '<name>' is bound … Unload it from the
        // Drivers tab first — translated, pointer to step 2.
        const who = esc(s.driver.bound || (s.driver.loaded || []).join(" "));
        el.innerHTML = `<div><b class="bad">The graphics driver '${who}' grabbed the card, and the hunt would break it. Nothing started.</b></div>` +
          `<div>Nothing was changed on the card.</div>` +
          `<div class="mbtnrow"><button class="btn go" data-gact="step2" type="button">Go back to step 2</button></div>` +
          (G.huntErr ? techRaw(G.huntErr) : ``);   // the plain prediction only —
        // techRaw carries TRUE server text (the last refusal) when there is
        // one; the console never fabricates a server message (spec §3)
        return;
      }
      el.innerHTML =
        `<div>We dip the card's power for a microsecond, many times, until its lock opens. <b>Nothing permanent happens in this step</b> — worst case is the card restarts.</div>` +
        `<div class="note">Verify before you commit: the unlock is glitch-tested HERE first, so you see the features working before any fuse changes. During the burn the console opens the tested safe window again whenever it's needed — any fuse change outside that window is rejected by design.</div>` +
        `<div class="note">Method: adaptive 3-way search (recommended) — it learns from each attempt and finds this card's safe window by itself. The window found is held open for the burn.</div>` +
        `<div class="note"><b class="warn">Flash the Pico before you connect it to the card.</b> A Pico that still holds another program can send the wrong signals to the card. If yours is connected but not flashed, turn the computer off, unplug it and take the wires off the Pico first.</div>` +
        `<div class="mbtnrow"><button class="btn go" data-gact="hunt" type="button">▶ Start the hunt</button>` +
        `<a class="glink" href="#" data-gact="advhunt">Advanced hunt options</a></div>` +
        `<details class="note"><summary>Advanced hunt options</summary><div class="note" style="margin-top:4px">` +
        `A fixed v_dip sweep is slower and may never converge — it lives in the Advanced console, ` +
        `<a class="glink" href="#" data-gact="advhunt">open in the Advanced console →</a></div></details>` +
        g3ResultBlock(s);
    } },
  { id: "s5", title: "Burn — permanent",
    preview: "Burns all waiting changes while the safe window is held open, checking each one — one trigger, and you still type BURN to confirm.",
    // task 43: NEVER revivable — executed burns are one-way; the done
    // header carries the locked-why and the result face names the exits.
    lockDone(s) { return true; },
    lockWhy: "burns are one-way",
    badge(s) { return passPending() ? "NEXT BURN" : ""; },
    derive(s) {
      // success path: a guide-started burn campaign finished with every
      // record VERIFY OK / ALREADY BURNED and the queue pruned empty
      // (guideBurnVerified reads ONLY the server's campaign status) —
      // step 5 completes and result() shows the cold-restart hand-off.
      // Pruned-but-incomplete keeps this step current (resume face); an
      // untouched empty queue has no start marker and stays locked.
      // task 37: noCard FIRST — a stale localStorage burn queue must never
      // re-arm the burn button on a card-less host (server would refuse).
      if (s.noCard) return "waiting";
      if (s.burnRunning) return "inprogress";
      if (!s.queueN && !s.running) return guideBurnVerified(s) ? "done" : "locked";
      return "current";
    },
    result(s) {
      return `<b class="ok">Queue empty</b> — every change verified and pruned; continue to the cold restart below.` +
        `<div class="note">Fuses written — this step can't be revised: burns ` +
        `are one-way. Here's what you can still do: the cold restart + unlock ` +
        `receipt (Step 6), and after the restart, another burn if you tick more.</div>`;
    },
    render(el, s) {
      // names/count describe the queue THIS pass composed (v2 BLOCKER): the
      // checked plan's names when known, else the composition selection —
      // never the raw selection against a differently-composed queue
      const from = (G.checkRes && !G.checkRes.error && (G.checkRes.names || []).length)
        ? G.checkRes.names : guidePlanSel();
      const names = from.map(n => { const f = invFeatures().find(x => x.name === n); return f ? plain150Scrub(f.label) : null; }).filter(Boolean);
      const c = G.checkRes && G.checkRes.counts;
      // the composed queue is the truth: two features on one row are one write
      const total = c ? G.checkRes.composed : s.queueN;
      // stale selection must never reach the typed gate (v2 MAJOR): the
      // gate opens only while the queue still matches the checked plan
      const ranOut = guideCheckRanOut(s);
      const unchecked = !!s.queueN && !s.queueChecked && !guidePlanChanged() && !G.stalePlan;
      const refused = G.checkRes && (G.checkRes.error || (G.checkRes.check || {}).error);
      const burnOk = s.queueN && s.queueChecked && !G.stalePlan && !guidePlanChanged() && !guidePlanStale() && !s.busyCheck;
      let html =
        `<div><b>${total} changes</b>${names.length ? " for " + esc(names.join(", ")) : ""} — all additions, all in the safe area. Order is fixed by the server and the tool refuses any row that isn't safe.</div>` +
        `<div class="mbtnrow"><span class="pill">${esc(s.winText)}</span>` +
        (passPending() ? `<span class="gphase-badge">More features ticked — they need another burn session</span>` : ``) + `</div>` +
        `<div class="note" style="margin-top:8px">Journal note: if a previous burn was interrupted and the tool cannot tell whether a row latched, it refuses to start until the journal is resolved — read its message and ask before continuing.</div>`;
      // task 51: at burn time a scarce card sees the slot math again, and
      // the gate's extra ack is named as what it is: a guide caution. The
      // hard refusal for an over-budget queue remains the server's guard.
      const bud5 = guideSlotBudget();
      if (bud5 && bud5.tier === "scarce")
        html += `<div style="margin-top:8px"><b class="bad">Scarce burn space:</b> ` +
          guideBurnSpaceLine(bud5) +
          `<span class="note">Guide caution: the burn gate will make you confirm what little stays — deliberate friction, not a new server rule.</span></div>`;
      // task-224 (owner: "the combined burn list is not accessible after the
      // check plan button ... should still be available to a user to review
      // before the actual burns happen"): the plan step's combined list
      // collapses to a one-liner once the user reaches the burn step, so
      // surface the EXACT row-by-row list the check verified right here —
      // same server-composed list, collapsed by default, expandable to
      // review every row before arming. G.plan.combined is the checked plan.
      if (G.plan) {
        html += gFullBurnReview(G.plan);
      } else if (guidePlanSel().length) {
        // 226b (226R AREA 1): s4 offers Recompute when no plan is shown;
        // s5 had no such affordance — a reader who lands here with a null
        // plan saw neither the combined list nor a way to summon it.
        // Mirror the s4 control (same explicit-intent path, 226 F2).
        html += `<div class="note" style="margin-top:8px">No plan is shown until you ask for one. ` +
          `<button class="btn" data-gact="planrefresh" type="button">Recompute plan</button></div>`;
      }
      // the real button + reason line live in these slots on EVERY face
      // (mountBurn re-parents after each render — no face may omit them
      // or the shared nodes would be orphaned by the innerHTML rebuild)
      const slots = `<div class="mbtnrow"><span id="g5slot"></span>` +
        `<button class="btn danger" id="g-burn" data-gact="burngate" type="button"${burnOk ? `` : ` disabled`}>⚡ Arm & burn queue (${s.queueN})</button>` +
        `<span class="note" id="g5reasonslot"${ranOut || unchecked || s.busyCheck ? ` style="display:none"` : ``}></span></div>` +
        (G.stalePlan || guidePlanChanged()
          ? `<div class="warn"><b>Your plan changed — run Check the plan again.</b> The burn gate stays locked until the queue is rebuilt from the current selection.</div>`
          : s.busyCheck ? `<div class="warn" id="g5recheck">Reading the card and checking the plan…</div>`
          : ranOut
          ? `<div id="g5recheck" style="margin:8px 0"><b class="warn">Check the plan again before you burn.</b> Your plan has not changed, but a check only counts for ${guideCheckMin()} minutes; checking only reads the card.` +
            `<div class="mbtnrow"><button class="btn go" data-gact="checkplan" type="button">Check again</button></div></div>`
          : unchecked
          ? `<div id="g5recheck" style="margin:8px 0"><b class="warn">Check the plan before you burn.</b> The waiting changes have not been checked since this page was opened; checking only reads the card.` +
            `<div class="mbtnrow"><button class="btn go" data-gact="checkplan" type="button">Check the plan</button></div>` +
            (refused ? g4CheckBlock() : ``) + `</div>`
          : guidePlanStale() ? g4CheckBlock() : ``) +
        (from.includes("devid")
          ? `<div class="warn" id="g5vbios" style="margin:8px 0"><b>Have the A100 VBIOS file ready first.</b> This plan includes the A100 ID, so after the cold restart the card will not start normally until you flash that VBIOS in step 8.</div>`
          : ``) +
        `<div class="note">This is permanent. There is no undo — you will be asked to type the word BURN.</div>`;
      if (s.burnRunning) {
        const burned = ((G.campaign && G.campaign.stats) || {}).burned || [];
        const okN = burned.filter(b => b.result === "VERIFY OK" || b.result === "ALREADY BURNED").length;
        el.innerHTML = html + slots +
          `<div style="margin-top:8px"><b>Burning — ${burned.length}/${G.burnN0 || s.queueN} records reported:</b></div>` +
          burned.map((b, i) => `<div>${b.result === "VERIFY OK" || b.result === "ALREADY BURNED"
            ? `<span class="ok">Change ${i + 1} of ${G.burnN0 || "?"}: ✓ ${esc(b.result.toLowerCase())}</span>`
            : `<span class="bad">Change ${i + 1}: ${esc(b.result)}</span>`}</div>`).join("") +
          // 178 item 10 / 184 item 4: each verified record carries
          // after_state (service.py _burn_records_in_window ships it) —
          // render its Predicted vs Actual row under it when a matching
          // preview was run; queue mirror partners arrive as their own
          // burned records and render as their own PVA rows.
          burned.map(b => predictedVsActualHtml(b)).join("");
        return;
      }
      if (G.busyBurn) { el.innerHTML = html + slots + `<div class="warn" style="margin-top:8px">Arming on the server…</div>`; return; }
      html += slots;
      if (G.armRes && G.armRes.error) {
        const e = G.armRes.error;
        const journal = /journal/i.test(e), recheck = /run Check queue first/.test(e);
        html += `<div style="margin-top:8px"><b class="bad">The burn was refused — nothing was changed.</b></div>` +
          `<div>${journal ? "A previous burn was interrupted and the tool cannot tell if a row latched. Ask for help before continuing unless you are sure."
                          : recheck ? "The plan's check had run out or no longer matched. Check the plan again, then burn."
                          : /mock mode/i.test(e) ? "This is a demo (mock) console — burns are real-hardware only."
                          : /Goldilocks/i.test(e) ? "The window closed before we got there — nothing was burned. Run the hunt again (step 4), then burn."
                          : "Read the refusal below before doing anything else."}</div>` +
          `<div class="mbtnrow">` + (recheck ? `<button class="btn go" data-gact="checkplan" type="button">Check again</button>`
            : `<button class="btn" data-gact="step3" type="button">Start the hunt again</button>`) + techRaw(e) + `</div>`;
      } else if (G.armRes && G.armRes.cancelled) {
        html += `<div class="note" style="margin-top:8px">Cancelled — nothing was armed.</div>`;
      }
      // honest outcome faces (CiMP PARTIAL → resume): verified burns are
      // permanent, the pruned queue is the resume path.
      const st = G.campaign || {};
      if (!s.running && G.burnN0 && s.queueN && st.finished) {
        const done = Math.max(0, G.burnN0 - s.queueN);
        html += `<div style="margin-top:8px"><b class="warn">${done} of ${G.burnN0} done — the window closed; remaining records are still queued.</b></div>` +
          `<div>Burns are one-way: the ${done} verified change(s) are now permanent; the rest were not attempted. Open a fresh window (step 4) and burn again — the queue below holds exactly what is left.</div>`;
      }
      if (!s.running && G.burnN0 && !s.queueN && st.finished) {
        html += `<div style="margin-top:8px"><b class="ok">Every record verified — the queue is empty.</b></div>`;
      }
      el.innerHTML = html;
    } },
  /* ============ P4 — step 6: cold restart + per-pass unlock receipts ==== */
  { id: "s6", title: "Cold restart + your unlock receipt",
    preview: "Power-cycle so the card re-reads its fuse settings, then prove the unlock is real — that proof is your receipt.",
    badge(s) { return passPending() ? "NEXT BURN" : ""; },
    derive(s) {
      // §2.3 coldN: the journal (server) holds verified burns attributed to
      // THIS card, or this session's guide burn campaign finished verified.
      // A queue that is not empty is a pass still in progress (s5 owns the
      // resume face); the receipt face then lists what is PARTIAL.
      // task 37: card-less never shows a receipt — a SAVED dump sets
      // D.serial, and a journal holding that serial must not fake
      // "all records VERIFY OK" on a host with no card.
      if (s.noCard) return "waiting";
      if (guideHistMine().length || guideBurnVerified(s)) return "current";
      return "locked";
    },
    render(el, s) {
      ensureInventory();
      const passN = guideCurPass();
      // the BEFORE snapshot can only be taken while the pre-reboot dump is
      // still the live one: a burn verified IN THIS SESSION means the dump
      // on screen is exactly the before picture (it re-reads after power-on)
      if (guideBurnVerified(s)) receiptStash(passN, s);
      // rev-123 B2: the presence evidence feeds the VRAM plan card,
      // so the fetch fires whenever vram is SELECTED or RECOMMENDED
      // (RECOMMENDED includes vram — Pass-1 green core), not only when a
      // burn history exists.
      if (!G.hbmTried && (guideHistMine().length || G.sel.includes("vram") ||
                          RECOMMENDED.includes("vram"))) {
        G.hbmTried = true;
        gget("/api/hbm").then(j => { G.hbm = j; G.sig = ""; renderGuide(); });
      }
      const rec = guideReceiptData(s);
      const pending = guideQueueRows();
      let h = "";
      if (rec.records.length || guideBurnVerified(s)) {
        h += guideReceiptFace(rec);
        // task 43 locked-why (matrix s6): the action repeats, the RECORD
        // never revises — the journal's word, not a client verdict
        h += `<div class="note">Save the full report before you go on, and keep a copy on another computer.</div>`;
      } else {
        h += `<div>Nothing has been burned yet that this card's journal can prove — the receipt writes itself the moment the server has verified records for this serial.</div>`;
        // 141 HIT-1(c): say WHY an empty receipt can be honest-but-hidden —
        // without a chip witness the slot's history is unverifiable as
        // THIS card's and stays folded away (same note the saved-dumps
        // drawer and the chip pill carry when the witness is missing).
        if (!D.chip && Array.isArray(G.histMine) && G.histMine.length)
          h += `<div class="note">No chip witness for this slot — slot ` +
               `history hidden until a chip is witnessed.</div>`;
      }
      // task 119: the combined burn list rides the FINAL REPORT too, next
      // to the unlock report + support bundle downloads — the same server
      // section as the plan step (single source). task 226 F2: the plan is
      // NEVER (re)compiled by mere arrival at this step — that was another
      // page-presence POST of /api/ff/plan. The section renders whatever
      // plan the user's own actions produced, or an explicit Recompute.
      const planLive = pending.length || !rec.records.length;
      if (planLive && !G.plan && !G.planErr && !G.planBusy && guidePlanSel().length)
        h += `<div class="note">No burn plan is shown — the plan is only ` +
             `compiled when you ask for one. ` +
             `<button class="btn" data-gact="planrefresh" type="button">Recompute plan</button></div>`;
      h += planLive && G.plan ? gFullBurnReview(G.plan) : ``;
      // primary action — rides the EXISTING cold-reboot flow (its confirm
      // copy, POST /api/system/reboot and server-side power-off
      // self-verification are reused untouched, never forked)
      h += `<div class="mbtnrow" style="margin-top:10px"><button class="btn go" data-gact="coldreboot" type="button">⏻ Cold reboot &amp; verify</button>` +
        `<button class="btn" data-gact="savereceipt" type="button">Save receipt</button>` +
        `<button class="btn go" data-gact="fullreport" type="button">Save full report (keep this file forever)</button>` +
        `<a class="glink" href="#" data-gact="supportbundle">Download support bundle</a></div>` +
        // task-129d: this step mirrors the server report's concise
        // hierarchy — the receipt card above IS the top block (card id,
        // one-line verdict, records); the teaching prose joins the
        // server's rule: never re-inflate the top block, hide it one
        // click deeper instead (nothing removed).
        `<details class="note" style="margin-top:6px"><summary>what the saved report is, and what a cold reboot does</summary>` +
        `<div class="note">if anything ever needs diagnosing, this one file tells the whole story — nothing else is needed.</div>` +
        `<div class="note">The machine is off for a minute. This page will reconnect by itself. A warm reboot keeps the card powered — only the full power-off makes the fuse chain re-read.</div></details>`;
      // honest mock face: refusal VERBATIM from the real POST response, raw
      // server JSON in a collapsed details (no state was advanced)
      if (G.rebootNote)
        h += `<div class="warn" style="margin-top:8px"><b>${esc(G.rebootNote)}</b> — nothing was powered off; the steps ahead stay available in this demo.</div>` +
             techRaw(G.rebootRaw || G.rebootNote);
      // §2.3 phase affordances: another pass to run, or the final summary
      const morePass = passPending();
      if (morePass && passN === 2)
        h += `<div class="mbtnrow" style="margin-top:10px"><button class="btn go" data-gact="step3" type="button">Plan the next burn</button></div>` +
          `<div class="note">Each burn session starts with a fresh cold restart.</div>`;
      else if (!morePass && !pending.length && G.sel.some(n => PASSMAP[n] === 2) &&
               invFeatures().length && invFeatures().every(f => f.status === "at-target" || f.status === "blocked" || !G.sel.includes(f.name))) {
        h += `<div style="margin-top:10px"><b class="ok">All selected changes are burned and verified.</b> Final receipt saved above — download it before the next stage.</div>` +
         `<div class="note">Next: make it an A100 — the <b>Become an A100</b> stage below takes its own consent; the DEVID pair can also burn in the same session as the main unlock (recommended — one glitch attempt total), or this stage burns it as its own final pass, then sequences the software stage through the shipped tools. Until you opt in your card keeps its 170HX identity — you can do this any time later.</div>` +
         `<div class="mbtnrow"><button class="btn" data-gact="idstage" type="button">Become an A100 →</button>` +
          `<a class="glink" href="#" data-gact="advrebrand">or the Advanced rebrand queue →</a></div>`;
      }
      el.innerHTML = h;
    } },
  /* ============ P4b — consented IDENTITY pass ("Become an A100") ========= */
  { id: "s7", title: "Become an A100 — identity (opt-in)",
    preview: "The final optional pass: two DEVID records rewrite the PCI identity. Its own consent, its own Check, its own typed BURN.",
    // task 43 tiers: consent un-granted = retractable (the switch itself,
    // with a confirm naming what clears — incl. un-burned DEVID queue
    // rows); once the DEVID pair is burned the stage is locked forever.
    lockDone(s) { return !!identityLanded(); },
    lockWhy: "fuses written — identity is permanent",
    badge(s) { return "IDENTITY"; },
    derive(s) {
      // task 37: identityLanded's DUMP path trusts D regardless of liveness
      // (a saved dump can carry both DEVID words) — a DONE identity on a
      // card-less host is the same vacuous class; settled stages WAIT.
      if (identityLanded() && !s.noCard) return "done";
      if (s.noCard) return "waiting";
      return guideRoadSettled(s) ? "current" : "locked";   // shown, not usable
    },
    lockedFace(s) {
      return `<div class="note">` + (G.sel.includes("devid")
        ? `The A100 ID is in your plan, so it burns with everything else in step 5. There is nothing extra to do here.`
        : `Optional: after your first burn you can give the card the A100 ID here. Skip it and your card stays a CMP 170HX.`) + `</div>`;
    },
    result(s) {
      const live = !s.saved && /20b5/i.test(String((D && D.device) || ""));
      return live
        ? `<b class="ok">Your card now reports itself as an A100 PCIe 80GB.</b> There is nothing more to do in this step.`
        : `<b class="ok">The A100 ID is burned.</b> It takes effect after the cold restart in step 6.`;
    },
    render(el, s) {
      const A = a100();
      const dup = identityQueuedCount();
      let h =
        `<div class="note">${esc(IDENTITY_SUMMARY)}</div>` +
        `<div class="note">${esc(IDENTITY_UNBOOT)}</div>` +
        `<div class="note">${esc(VBIOS_ATTACH_NOTE)}</div>` +
        `<details class="note"${A.on ? " open" : ""} id="g-a100-stage">` +
        `<summary><b>Become an A100</b> — consent, typed</summary>` +
        `<div class="mbtnrow" style="justify-content:flex-start;margin-top:6px">` +
        `<label style="display:flex;gap:8px;align-items:center"><input type="checkbox" id="g-a100-on"${A.on ? " checked" : ""}> Become an A100 (identity pass — OFF means your card stays a 170HX)</label></div>` +
        `<div class="note">${esc(IDENTITY_PREREQ)}</div>`;
      if (!A.on) {
        h += `<div class="note"><b>${esc(IDENTITY_OPTOUT)}</b> ${esc(IDENTITY_RULES)}</div></details>`;
        el.innerHTML = h; return;
      }
      if (!A.typed) {
        h += `<div style="margin-top:6px"><b>Type this sentence to enable queueing:</b>` +
          `<div class="note">${esc(IDENTITY_SENTENCE)}</div>` +
          `<input type="text" id="g-a100-sentence" style="width:100%;margin-top:4px" autocomplete="off" placeholder="type the sentence exactly">` +
          `<div class="note">The typed BURN gate at burn time is unchanged and stays the operative protection.</div></div></details>`;
        el.innerHTML = h; return;
      }
      h += `<div class="ok" style="margin-top:6px">✓ Consent sentence accepted.</div>`;
      if (A.planBusy) h += `<div class="note">Loading the identity plan…</div>`;
      else if (A.planErr) h += `<div class="bad">The plan route refused — nothing queued: ${esc(A.planErr)}</div>` +
        `<div class="mbtnrow"><button class="btn" data-gact="idplan" type="button">Try the plan again</button></div>`;
      else if (!A.plan) h += `<div class="mbtnrow"><button class="btn go" data-gact="idplan" type="button">🔎 Load the identity plan</button></div>` +
        `<div class="note">GET /api/rebrand/plan?sku=80 — the server picks the legal rows from the LIVE layout. This PLANS queue entries only; burning still goes through the queue.</div>`;
      else {
        h += `<div style="margin-top:6px"><b>What it burns — the two DEVID records (recommended: burn them with the main unlock — one session, one glitch attempt total; this stage is the optional separate pass):</b></div>` +
          `<div class="mono" style="margin:4px 0">` +
          (A.plan.records || []).map(r =>
            `${esc(r.label)} · word 0x${(r.value >>> 0).toString(16).toUpperCase()} · row ${r.row}`).join("<br>") +
          `</div>` +
          `<div class="note">chain 2, blocks 37/38, data 0x416A (the A100 PCIe 80GB identity) — the same words the Advanced rebrand queues.</div>` +
          `<div class="note">${esc(IDENTITY_RULES)}</div>`;
        if (dup >= 2) h += `<div class="note">DEVID pair already in the burn queue — nothing to add.</div>`;
        else if (!A.added) h += `<div class="mbtnrow"><button class="btn go" data-gact="idadd" type="button">＋ Queue the DEVID pair</button></div>`;
        if (A.note) h += `<div class="warn">${esc(A.note)}</div>`;
        if (dup >= 2 || A.added) {
          const chk = A.checked && A.checked.check;
          if (A.checkBusy) h += `<div class="note">Running Check the plan…</div>`;
          else if (!A.checked || !A.checked.ok) {
            h += `<div class="mbtnrow"><button class="btn go" data-gact="idcheck" type="button">Check the plan</button></div>`;
            if (chk && chk.error) h += `<div class="bad">Check refused: ${esc(chk.error)}</div>` + techRaw(JSON.stringify(chk));
          } else {
            h += `<div class="ok">Check passed — the server accepted THIS exact queue (${chk.count} record(s), fresh ${Math.round((chk.fresh_s || 300) / 60)} min).</div>` +
              `<div class="mbtnrow"><button class="btn go" data-gact="idburn" type="button">⚡ Burn the identity pass</button></div>` +
              `<div class="note">This is permanent. There is no undo — you will be asked to type the word BURN. Its OWN typed BURN: a pass never inherits a previous pass's consent. The identity change takes effect at next cold boot (COLD BOOT, PSU off).</div>`;
            if (G.busyBurn) h += `<div class="note">Arming on the server…</div>`;
            else if (G.armRes && G.armRes.error)
              h += `<div class="bad">The burn was refused — nothing was changed.</div><div>${esc(G.armRes.error)}</div>` + techRaw(G.armRes.error);
            else if (G.armRes && G.armRes.cancelled)
              h += `<div class="note">Cancelled — nothing was armed.</div>`;
            else if (G.armRes && G.armRes.started)
              h += `<div class="ok">Identity burn running — watch the record lines in step 5.</div>`;
          }
          if (!identityLanded() && !(G.campaign && G.campaign.running))
            h += `<div style="margin-top:6px"><a class="glink" href="#" data-gact="idskip">Already burned and cold-booted on this card? Mark the identity pass done — your attestation; this console sees no journal record for it.</a></div>`;
        }
      }
      h += `</details>`;
      el.innerHTML = h;
    } },
  /* ============ P4b — A100 SOFTWARE stage (shipped tools, sequenced) ===== */
  { id: "s8", title: "Finish the A100 setup — backups, VBIOS, ECC",
    preview: "The last console-operable steps of the conversion, reusing the shipped backup/flash/ECC controls and their confirm dialogs verbatim.",
    // task 43: an executed VBIOS flash / ECC patch is history — no Revise
    // header once either ran. A done-by-attestation stage stays revivable
    // (remove the attestations; nothing was written).
    revise: "swunskip",
    reviseGate(s) { const A = a100();
      return !((A.sw.vbRes && A.sw.vbRes.ok) || (A.sw.ecc && A.sw.ecc.ok)); },
    lockDone(s) { const A = a100();
      return !!((A.sw.vbRes && A.sw.vbRes.ok) || (A.sw.ecc && A.sw.ecc.ok)); },
    lockWhy: "flash + ECC patch are history",
    derive(s) {
      const A = G.a100;
      if (!identityLanded() && !(A && A.on && A.skip)) return s.noCard ? "waiting" : "locked";
      // task 37: session verdicts are never re-validated — a card pulled
      // mid-session must not keep three green pills and a done stage; the
      // uniform waiting face replaces the body (pills included).
      if (s.noCard) return "waiting";
      const {st1, st2, st3, stR, okk} = swSteps(a100());
      return (okk(st1) && okk(st2) && okk(stR) && okk(st3) && !swCard().restart_due) ? "done" : "current";
    },
    lockedFace(s) {
      return `<div class="note">Here you save backups of the current VBIOS and InfoROM, flash the A100 VBIOS, and patch the InfoROM for ECC. ` +
        (G.sel.includes("devid") ? `This step opens once the A100 ID is burned.`
          : `Only needed if you give the card the A100 ID; it opens after that is burned.`) + `</div>`;
    },
    result(s) {
      // the cold-cycle control stays on the done face — ECC and the burned
      // DEVID only activate at the next COLD BOOT (PSU off), so the stage's
      // final action IS the cold cycle (same shipped handler as step 6)
      return `<b class="ok">The A100 setup is done.</b> Backups, the A100 VBIOS and ECC are in place, and the last restart has loaded them.` + swBarNote();
    },
    render(el, s) {
      const A = a100();
      const {st1, st2, st3, stR, okk} = swSteps(A);
      const skip = (k, what) => `<a class="glink" href="#" data-gact="swskip" data-feat="${k}">${esc(what)}</a>`;
      const jface = (j, okLine) => {
        if (!j) return "";
        if (j.error) return `<div class="bad">${esc(j.error)}</div>` + techRaw(JSON.stringify(j));
        if (j.cancelled) return `<div class="note">Cancelled — nothing was written.</div>`;
        if (j.note && !j.ok) return `<div class="note">${esc(j.note)}</div>`;
        if (j.ok) return `<div class="ok">${esc(okLine(j))}</div>`;
        return "";
      };
      const card = (j, done) => !j ? `` : j.cancelled ? `<div class="note">Cancelled. Nothing was written.</div>`
        : j.note && !j.ok && !j.error && !(j.steps || []).length ? `<div class="note">${esc(j.note)}</div>` : flashDoneHtml(done(j));
      const live = `<div id="sw-live">${flashLiveHtml({op: {flash: "vbios", ecc: "ecc", dry: "ecc"}[A.sw.busy] || "backup", phases: A.sw.busy === "dry" ? [{name: "test", s: 0}] : []})}</div>`;
      const reboot = `<div class="mbtnrow"><button class="btn go" data-gact="coldreboot" type="button">⏻ Cold restart</button></div>`;
      const part = (n, title, st) => `<div style="margin-top:14px"><b>${n}. ${title}</b> ${swPill(st)}</div>`;
      let h = `<div>Your card has the A100 ID but still needs the matching software. Do these parts in order.</div>`;
      h += part(1, "Save backups", st1) +
        `<div class="note">Copies what is on the card now to this computer. Nothing on the card changes.</div>` +
        `<div class="mbtnrow"><button class="btn" data-gact="swvbb" type="button"${A.sw.busy === "vb" ? " disabled" : ""}>💾 Save current VBIOS</button>` +
        `<button class="btn" data-gact="swifr" type="button"${A.sw.busy === "ifr" ? " disabled" : ""}>💾 Save current InfoROM</button>` +
        (st1 === "waiting" ? skip("s1", "I already have both backups") : ``) + `</div>` +
        (A.sw.busy === "vb" || A.sw.busy === "ifr" ? live : ``) +
        card(A.sw.vb, j => backupDone(j, "VBIOS")) + card(A.sw.ifr, j => backupDone(j, "InfoROM"));
      const rom = window.__guideVbRom ? window.__guideVbRom() : null;
      const drvBad = G.driver && (((G.driver.loaded || []).length) || G.driver.bound);
      h += part(2, "Flash the A100 VBIOS", st2);
      // a flash that is running or has a result is always shown
      if (!okk(st1) && A.sw.busy !== "flash" && !A.sw.vbRes) h += `<div class="note">Opens after both backups are saved. The card will not start normally until this part is done, which is expected.</div>`;
      else {
        h += `<div class="note">Replaces the card's VBIOS with the A100 one. If a flash is interrupted the card may need recovery, so do not turn the computer off while it runs.</div>`;
        if (drvBad) h += `<div class="warn">The NVIDIA driver is loaded (${esc((G.driver.loaded || []).join(", ") || G.driver.bound)}). Unload it before flashing.</div>` +
          `<div class="mbtnrow"><button class="btn" data-gact="swunload" type="button"${A.sw.busy === "unload" ? " disabled" : ""}>Unload the driver</button></div>`;
        h += jface(A.sw.unload, j => "Driver unloaded.") +
          `<div class="mbtnrow"><button class="btn" data-gact="swrompick" type="button">📁 Choose the VBIOS file</button>` +
          (rom ? `<span class="mono">${esc(rom.path)}</span>` : `<span class="note">No file chosen yet.</span>`) + `</div>` +
          `<div class="mbtnrow"><button class="btn danger" data-gact="swflash" type="button"${(rom && !A.sw.busy && !drvBad) ? "" : " disabled"}>⚡ Flash this VBIOS</button>` +
          (st2 === "waiting" && !A.sw.busy ? skip("s2", "This card already has the A100 VBIOS") : ``) + `</div>`;
        h += A.sw.busy === "flash" ? live : card(A.sw.vbRes, j => vbiosDone(j, A.sw.vbFile));
      }
      h += part(3, "Cold restart, to load the new VBIOS", stR);
      if (!okk(st2)) h += `<div class="note">Comes after the flash.</div>`;
      else if (!okk(stR)) h += `<div class="note">The card keeps running its old VBIOS until it loses power. The computer turns off for about a minute, then this page reconnects by itself.</div>` + reboot;
      h += part(4, "Turn on ECC", st3);
      if ((!okk(st2) || !okk(stR)) && A.sw.busy !== "ecc" && !A.sw.ecc) h += `<div class="note">Opens after the cold restart.</div>`;
      else {
        const dryOk = A.sw.eccDry && A.sw.eccDry.ok;
        h += `<div class="note">Changes one setting in the card's InfoROM, and it is hard to undo. The test run comes first and writes nothing.</div>` +
          `<div class="mbtnrow"><button class="btn" data-gact="swdry" type="button"${A.sw.busy === "dry" ? " disabled" : ""}>Test run (writes nothing)</button>` +
          `<button class="btn danger" data-gact="swapply" type="button"${(dryOk && !A.sw.busy) ? "" : " disabled"}${dryOk ? "" : ` title="do the test run first"`}>🔐 Turn on ECC</button>` +
          (st3 === "waiting" ? skip("s3", "ECC is already on") : ``) + `</div>` +
          (A.sw.busy === "ecc" || A.sw.busy === "dry" ? live
            : A.sw.ecc && !A.sw.ecc.cancelled ? card(A.sw.ecc, eccDone) : card(A.sw.eccDry, eccDone) + card(A.sw.ecc, eccDone));
      }
      h += `<div style="margin-top:14px"><b>5. Restart, to finish</b></div>` +
        `<div class="note">ECC turns on with this restart. A normal restart is enough.${okk(st3) ? " The button does a cold one, which works too." : ""}</div>` + (okk(st3) ? reboot : ``) + swBarNote();
      if (G.rebootNote)
        h += `<div class="warn"><b>${esc(G.rebootNote)}</b> — the computer was not turned off.</div>` +
             techRaw(G.rebootRaw || G.rebootNote);
      h += `<details class="note" id="g-a100-next" style="margin-top:10px"><summary>What the console does not do for you</summary>` +
        `<div>${esc(A100_POINTER)}</div></details>`;
      el.innerHTML = h;
    } },
];

function guideColdSinceBurn() {
  const at = ((G.reboot || {}).at || 0) * 1000;       // server: epoch seconds
  const last = Math.max(0, ...guideHistMine().map(e => Date.parse(e.ts) || 0));
  return at > 0 && at > last;
}
function guideHere(m, s) {
  // several steps can be usable at once; the reader stands on exactly one.
  // Work in progress is its own marker.
  const ids = GUIDE.map(x => x.id);
  if (ids.some(id => m[id] === "inprogress")) return "";
  // step 1 stays open on a card without a readable serial; once its numbers
  // are on screen there is nothing to do there
  const read = s && s.rows > 0 && s.totals && s.totals.have_data && !s.saved && !s.paused;
  const open = ids.filter(id => m[id] === "current");
  // everything planned is burned: the hunt is usable again, but the reader's
  // next step is the restart, then the A100 setup
  if (m.s6 === "current" && s && !s.queueN && !s.winOpen && !passPending())
    return !guideColdSinceBurn() ? "s6" : m.s8 === "current" ? "s8" : "end";
  const here = (read && open[0] === "s1" && open[1]) || open[0] || "";
  return here === "s6" && m.s8 === "current" && guideColdSinceBurn() ? "s8" : here;
}
function renderGuide(state) {
  state = state || guideState();
  const sig = JSON.stringify([state.totals, state.rows, state.serial, state.started,
    state.running, state.driver, state.busy, state.noCard, state.paused,
    state.saved, state.interp, G.blacklistOn, G.opLog,
    state.queueN, state.queueChecked, state.winOpen, state.winText,
    state.burnRunning, state.attempts, huntStalled(),
    (((G.campaign || {}).stats || {}).burned || []).length, G.sel, G.invErr,
    G.plan && G.plan.summary, G.planErr, G.planBusy, G.checkRes, G.huntErr,
    G.armRes, G.busyHunt, G.busyCheck, G.busyBurn,
    // freshness/success flips must re-render even with no other change
    guidePlanStale(), guidePlanChanged(), guideBurnVerified(state),
    G.stalePlan, G.invGiveUp,
    // P4 step-6 inputs (small signatures only — events are joined by count
    // + last ts; a new verified burn or cold cycle MUST force a re-render)
    G.rebootNote, G.reboot && G.reboot.at,
    (G.hist || []).length + ":" + ((G.hist || []).slice(-1)[0] || {}).ts,
    // P4b consented-stage inputs — switch = persisted user intent, the
    // rest derived verdicts / queue counts (swStepsSig: small booleans)
    (G.a100 ? [G.a100.on, G.a100.typed, G.a100.added,
               !!(G.a100.checked && G.a100.checked.ok), G.a100.skip,
               identityQueuedCount(), swStepsSig(G.a100),
               !!(window.__guideVbRom && window.__guideVbRom())] : null),
    identityLanded(),
    (D && D.serial) || ""]);
  if (sig === G.sig) return;      // nothing visible changed — keep DOM (and any
  G.sig = sig;                    // reparented native controls) stable
  const host = document.getElementById("gsteps");
  if (!host) return;
  if (!G.huntFit) {
    G.huntFit = true;
    huntFit("gsteps", "s3-body", () => { G.sig = ""; renderGuide(); });
  }
  // task 48: per-step render-on-change. Every visible step's FULL markup is
  // composed detached (GUIDE face renderers write into the passed element
  // only — verified by grep: no face queries the live document), then each
  // step is compared against the last string painted into it. Unchanged
  // steps keep their element identity and produce ZERO mutations; changed
  // steps repaint in place (head/class/body) so the MutationObserver still
  // attributes the churn to them. A full #gsteps rebuild happens only when
  // the visible-step SET changes (phase machine, first paint).
  const steps = [];
  let s5Active = false;
  const stat = {};
  GUIDE.forEach(st => { stat[st.id] = st.derive(state); });
  const here = guideHere(stat, state), hereAt = GUIDE.findIndex(x => x.id === here);
  GUIDE.forEach((st, i) => {
    const status = stat[st.id];
    const aside = status === "current" && st.id !== here;
    const cls = status + (aside ? " g-next" : "");
    // P4b: the consented A100 stages are ABSENT (not dimmed stubs) until
    // the journey actually reaches them (§2.3 phase machine)
    if (status === "hidden") return;
    if (st.id === "s5" && (status === "current" || status === "inprogress"))
      s5Active = true;
    const past = st.id === "s6" && aside && (here === "s8" || here === "end");
    const tag = {done: "✓ done", inprogress: "in progress",
      current: past ? "✓ done" : here === "end" ? (st.id === "s7" ? "optional" : "") : !aside ? "you are here" : st.id === "s7" ? "optional" : i > hereAt ? "up next" : ""}[status] || "";
    // task 43 Revise doctrine — every visible step, every state, exactly
    // one of: a 'Revise this step' control (its result is client-
    // reversible) or a locked-why face (permanent). No dead ends.
    const revOk = status === "done" && st.revise &&
                  (!st.reviseGate || st.reviseGate(state));
    const lockOk = !revOk && status === "done" && st.lockDone &&
                   st.lockDone(state);
    // addendum §2.3 pass badge (plumbing mandated there; steps 3–5)
    const badge = (st.badge && status !== "locked" && status !== "done" &&
                   status !== "waiting") ? st.badge(state) : "";
    const head = `<div class="ghead"><span class="gnum">${status === "done" ? "✓" : i + 1}</span>` +
      `<span class="gtitle">${esc(st.title)}</span>` +
      (badge ? `<span class="gphase-badge">${esc(badge)}</span>` : "") +
      (tag ? `<span class="gstate-tag">${tag}</span>` : "") +
      (revOk ? `<button class="btn grev-btn" type="button" data-gact="${st.revise}"` +
        (st.reviseTip ? ` title="${esc(st.reviseTip)}"` : ``) +
        `>Revise this step</button>` : ``) +
      (lockOk ? `<span class="gstate-tag grev-locked">locked — ${esc(st.lockWhy || "permanent")}</span>` : "") +
      `</div>`;
    // face -> string, painted into a detached body (never touches the page)
    const probe = document.createElement("div");
    try {
      if (status === "done")
        probe.innerHTML = st.result ? st.result(state) : `<span class="note">Done.</span>`;
      else if (status === "locked") {
        const lf = st.lockedFace ? st.lockedFace(state) : "";
        probe.innerHTML = lf || `<div class="note">${esc(st.preview || "Comes after the previous steps.")}</div>`;
      }
      else if (status === "waiting")
        probe.innerHTML = guideWaitingFace(state);   // task 37 card-less face
      else if (st.render)
        st.render(probe, state);
      else   // stub step with no face yet (P4 replaces the s6 stub) — dim line only
        probe.innerHTML = `<div class="note">${esc(st.preview || "Comes after the previous steps.")} ` +
          `<span class="note">— the guided flow for this step arrives with the next phase.</span></div>`;
    } catch (e) { throw e; }   // callers swallow; the finally arm still re-mounts
    steps.push({ st, status, cls, head, body: probe.innerHTML });
  });
  const order = steps.map(x => x.st.id).join(",");
  const full = UI_HTML["gsteps-order"] !== order;
  const snap = uiSnap();
  let painted = false;
  try {
    if (full) {
      // STABLE-HOLDER RULE: park the borrowed burn nodes in the Advanced
      // pane BEFORE the rebuild — nothing that innerHTML replaces may
      // contain them.
      mountBurn(false);
      UI_HTML["gsteps-order"] = order;
      host.innerHTML = steps.map(x =>
        `<div class="gstep g-${x.cls}" id="${x.st.id}">${x.head}` +
        `<div class="gbody" id="${x.st.id}-body">${x.body}</div></div>`).join("");
      for (const x of steps) {
        UI_HTML["ghead:" + x.st.id] = x.head;
        UI_HTML["gbody:" + x.st.id] = x.body;
      }
      painted = true;
    } else {
      for (const x of steps) {
        const cur = document.getElementById(x.st.id);
        if (!cur) { painted = true; continue; }   // raced away -> full pass
        const cls = "gstep g-" + x.cls;
        if (cur.className !== cls) { cur.className = cls; painted = true; }
        if (uiPaint("ghead:" + x.st.id, cur.querySelector(".ghead"), x.head)) painted = true;
        if (uiPaint("gbody:" + x.st.id, cur.querySelector(".gbody"), x.body)) painted = true;
      }
      // a step that vanished under an unchanged order list (rare): rebuild
      if (steps.some(x => !document.getElementById(x.st.id))) {
        mountBurn(false);
        host.innerHTML = steps.map(x =>
          `<div class="gstep g-${x.cls}" id="${x.st.id}">${x.head}` +
          `<div class="gbody" id="${x.st.id}-body">${x.body}</div></div>`).join("");
        painted = true;
      }
    }
    g1native();   // idempotent (parent-guarded): after a mode switch the
                  // natives must re-home even when every face was identical
  } finally {
    // the finally arm is load-bearing: even when a face THROWS (callers
    // swallow), the borrowed nodes are re-mounted instead of sitting
    // stranded while the sig memo blocks every later render
    // the real button + reason line live in these slots on EVERY face
    // mount (and a body repaint detaches them — appendChild re-mounts the
    // SAVED references)
    mountBurn(s5Active && document.body.classList.contains("mode-simple"));
  }
  if (painted) uiRestore(snap);
  const gi = document.getElementById("ginterp");
  if (gi) uiText(gi, state.interp ||
    (state.noCard ? "no card in the slot" : "no interpretation lines yet"));
}

// ---- guide actions (delegated: survives every body re-render) ----
function guideFeatFocus(feat) {
  // LANDING side of the picker's `more details →` (capture-harness bug
  // 4 trace): the link always existed on every card (gcCard emits it
  // unconditionally); what was missing was a consumer for #feature=<name>.
  // The Advanced Feature-inventory rows now carry #invfeat-<name> anchors:
  // scroll + flash there; if the inventory card has not been loaded yet,
  // ONE click of the real Refresh inventory button rides the existing
  // loader. Bounded, and if the row never appears (card bound, refusal)
  // nothing is invented — the deep-link URL still stands.
  if (!feat) return;
  let tries = 0;
  const step = () => {
    const e = document.getElementById("invfeat-" + feat);
    if (e) { e.scrollIntoView({block: "center"});
             e.classList.remove("invflash"); void e.offsetWidth;
             e.classList.add("invflash"); return; }
    if (tries++ === 0) { const b = document.getElementById("invbtn");
                         if (b && !b.disabled) b.click(); }
    if (tries < 20) setTimeout(step, 400);
  };
  step();
}

function guideAct(act, feat) {
  if (act === "planrefresh") {
    // task 226 F2 (c): the ONLY way to (re)compile a plan without a
    // selection change or a browse-mode transition — an explicit click
    // on Recompute, riding the same debounced, generation-guarded path.
    G.planBusy = false;
    schedulePlan();
    G.sig = ""; renderGuide();
  } else if (act === "rescan" || act === "revisecard") {
    // task 43: s1 'Revise this step' IS the re-read — nothing clears
    if (window.__guideRescan) window.__guideRescan();
    G.sig = ""; renderGuide();
  } else if (act === "rawdump") {
    openDSheet(act);        // P50: in-place info sheet; no implicit mode flip
  } else if (act === "step2") {
    const e = document.getElementById("s2");
    if (e) e.scrollIntoView({block: "center"});
  } else if (act === "step3") {
    const e = document.getElementById("s3");
    if (e) e.scrollIntoView({block: "center"});
  } else if (act === "unload") guideDriverOp();
  else if (act === "revisedriver") guideDriverReattach();
  else if (act === "reviseplan") guidePlanRevise();
  else if (act === "revisehunt") guideHuntRevise();
  else if (act === "swunskip") {
    const A = a100();
    A.sw.s1Skip = A.sw.s2Skip = A.sw.s3Skip = false;
    G.sig = ""; renderGuide();
  } else if (act === "step5") {
    const e = document.getElementById("s5");
    if (e) e.scrollIntoView({block: "center"});
  } else if (act === "hunt") guideHunt();
  else if (act === "huntstop") {
    const b = document.getElementById("gc-stop");
    if (b && !b.disabled) b.click();              // the real stop handler
  } else if (act === "revert") {
    const b = document.getElementById("gc-revert");
    if (b && !b.disabled) b.click();              // its own confirm dialog stays
  } else if (act === "checkplan") guideCheckPlan();
  else if (act === "presetrec") guidePresetApply("recommended");
  else if (act === "presetfull") guidePresetApply("full");
  else if (act === "invrefresh") {
    G.invTried = false; G.invBusy = false;
    G.invTries = 0; G.invGiveUp = false; ensureInventory(true);
    G.sig = ""; renderGuide();
  } else if (act === "advhunt") {
    openDSheet(act);        // P50: in-place info sheet; no implicit mode flip
  } else if (act === "advfeat") {
    // §4 deep-link now rides the sheet: the sheet explains the feature row,
    // and its footer carries the #feature=<name> deep-link verbatim once the
    // user opts in (the P4 Explorer highlight reads #feature=<name>)
    openDSheet(act, feat);
  } else if (act === "coldreboot") {
    // ride the EXISTING cold-reboot flow verbatim: click the real top-bar
    // button (its byte-exact confirm, POST /api/system/reboot and the
    // reconnect loop are the single implementation)
    const b = document.getElementById("coldbootbtn");
    if (b) b.click();
  } else if (act === "savereceipt") {
    guideSaveReceipt(guideReceiptData(guideState()));
  } else if (act === "combodl") {
    // task 119: save the combined burn list — the server's own markdown
    // string for the SAME rows the section renders (plan payload
    // `combined`); GET /api/ff/combined.md re-serves byte-identical
    // bytes from the same builder for the same selection.
    const c = G.plan && G.plan.combined;
    if (!c || c.error || typeof c.markdown !== "string") return;
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([c.markdown],
                                          {type: "text/markdown"}));
    a.download = "ga100-combined-burn-list.md";
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 30000);
  } else if (act === "fullreport") {
    // task 52: the save-forever package — the browser download is the
    // server's built-then-200 zip (GET /api/full_report/zip), never a
    // streaming partial file. G12: scoped to THIS selection (bdf +
    // chip witness), not the effective default slot.
    const a = document.createElement("a");
    a.href = "/api/full_report/zip" + reportScopeQs();
    document.body.appendChild(a);
    a.click();
    a.remove();
  } else if (act === "supportbundle") {
    const b = document.getElementById("abtn");   // the real bundle handler
    if (b) b.click();
  } else if (act === "advrebrand") {
    openDSheet(act);        // P50: in-place info sheet; no implicit mode flip
  } else if (act === "burngate") {
    // the typed gate opens ONLY while the queue still matches the checked
    // plan (belt-braces behind the disabled button attribute)
    if (G.stalePlan || guidePlanChanged()) return;
    openBurnGate();
  } else if (act === "idstage") {
    const e = document.getElementById("s7");
    if (e) e.scrollIntoView({block: "center"});
  } else if (act === "idplan") {
    const A = a100();
    if (!A.planBusy && !A.plan) a100PlanLoad();
  } else if (act === "idadd") {
    const A = a100();
    if (A.typed && A.plan && !A.added) a100Add();
  } else if (act === "idcheck") {
    const A = a100();
    if (A.typed && (A.added || identityQueuedCount() >= 2)) a100CheckPlan();
  } else if (act === "idburn") {
    const A = a100();
    if (A.checked && A.checked.ok) openBurnGate();
  } else if (act === "idskip") {
    a100().skip = true; G.sig = ""; renderGuide();
  } else if (act === "swvbb") swBackup("vb");
  else if (act === "swifr") swBackup("ifr");
  else if (act === "swunload") swUnload();
  else if (act === "winfix") winDo("fix");
  else if (act === "winon") winDo("startup_on");
  else if (act === "winoff") winDo("startup_off");
  else if (act === "swrompick") {
    const b = document.getElementById("vb-pick");   // the real ROM picker
    if (b) b.click();
  } else if (act === "swflash") swVbFlash();
  else if (act === "swdry") swEccDry();
  else if (act === "swapply") swEccApply();
  else if (act === "swskip") {
    const A = a100();
    A.sw[String(feat || "") + "Skip"] = true;
    G.sig = ""; renderGuide();
  }
}
document.getElementById("tab-guide").addEventListener("click", e => {
  const a = e.target.closest ? e.target.closest("a[data-gl], [data-gact]") : null;
  if (!a) return;
  e.preventDefault();
  if (a.dataset.gl) { openGlossary(a.dataset.gl); return; }
  guideAct(a.dataset.gact, a.dataset.feat);
});
document.getElementById("tab-guide").addEventListener("change", e => {
  if (e.target && e.target.id === "g2-bl") G.blacklistOn = !!e.target.checked;
  if (e.target && e.target.id === "g-a100-on") {
    // P4b consent switch — persisted user INTENT (like ga100.guideSel);
    // the typed sentence and every verdict stay per-session/server reads.
    // task 43 tier 1-3: retracting consent BEFORE the identity burn is
    // reversible — it clears the typed sentence AND the un-burned DEVID
    // rows the consent queued (never history, never receipts). Tier 4:
    // once the pair is landed the face refuses (locked, no dead end).
    const A = a100();
    if (A.on && !e.target.checked) {
      if (identityLanded() || (G.campaign && G.campaign.running)) {
        // locked or mid-campaign — the confirm could not honestly land
        e.target.checked = true; G.sig = ""; renderGuide(); return;
      }
      const nId = identityQueuedCount();
      const msg = "Withdraw the A100 identity consent." +
        (nId ? " Clears the typed sentence and removes the " + nId +
               " DEVID rows from the burn queue — the journal holds no " +
               "identity record for this card, so nothing was burned."
             : " Clears the typed sentence — nothing was queued.") +
        (G.sel.includes("devid")
          ? " Also unticks the DEVID card in the feature picker — a " +
            "dangling tick would plan the identity rows again on the " +
            "next Check without this consent."
          : "") +
        " Your card keeps its CMP 170HX identity; you can opt in again any time.";
      if (!confirm(msg)) { e.target.checked = true; G.sig = ""; renderGuide(); return; }
      A.on = false; a100SwitchSave(false); A.typed = false;
      A.added = 0; A.checked = null; A.note = "";
      if (nId && window.__guideIdentityClear) window.__guideIdentityClear();
      // task 202: the picker card rides the SAME consent — withdrawing
      // it also unticks the devid card, through the exact path a
      // checkbox edit uses (selection = planning intent only).
      if (G.sel.includes("devid")) {
        G.sel = G.sel.filter(x => x !== "devid");
        guideSelSave();
        guideSelChanged();
        schedulePlan();
      }
      G.sig = ""; renderGuide(); return;
    }
    A.on = !!e.target.checked;
    a100SwitchSave(A.on);
    if (!A.on) A.typed = false;
    G.sig = ""; renderGuide();
  }
  if (e.target && e.target.classList.contains("gcbox")) {
    const n = e.target.dataset.feat;
    // task 217: the collapsed engines card is not an inventory entry —
    // its ONE tick maps onto the member keys in G.sel (guideEngineTog);
    // the plan plumbing never sees the card, only the member keys.
    if (n === ENGINE_CARD) {
      guideEngineTog(e.target.checked);
      G.sig = ""; renderGuide(); return;
    }
    const f = invFeatures().find(x => x.name === n);
    // fail-early rule: blocked / at-target features can never reach the
    // selection (disabled inputs fire no change event — this is the
    // belt-braces guard for a stale render; never a refusal after clicking)
    if (!f || f.status === "blocked" || f.status === "at-target") {
      e.target.checked = G.sel.includes(n); return;
    }
    // task 202: the devid card rides the EXISTING identity-stage consent
    // ritual — ticking it without the persisted consent (ga100.a100.on,
    // the Become-an-A100 switch's own flag) pops the identity
    // confirmation; a refusal reverts the tick. Accepting grants the
    // SAME consent flag the stage's switch uses; the stage's typed
    // sentence + typed BURN gates stay exactly as strong as before, and
    // every server gate is untouched.
    // task 218 (owner reversal of task-216): ticking p2p pops the warning
    // EVERY tick — there is no persisted acknowledgement. Declining
    // reverts the tick; acknowledging means the user wants the burn, so
    // the tick stands and p2p composes like any other card.
    if (n === "p2p" && e.target.checked) {
      if (!confirm(P2P_WARNING)) {
        e.target.checked = false;
        G.sig = ""; renderGuide(); return;
      }
    }
    if (n === "devid" && e.target.checked && !a100().on) {
      if (!confirm(IDENTITY_CARD_CONSENT)) {
        e.target.checked = false;
        G.sig = ""; renderGuide(); return;
      }
      const A0 = a100();
      A0.on = true; a100SwitchSave(true);
    }
    if (e.target.checked) { if (!G.sel.includes(n)) G.sel.push(n); G.lastTog = n; }
    else { G.sel = G.sel.filter(x => x !== n); G.lastTog = n; }
    guideSelSave();          // selection ONLY — step state stays derived
    G.planErr = null;
    guideSelChanged();       // §7: selection change = queue edit (v2 MAJOR)
    schedulePlan();          // 500 ms debounce → budget line refresh
    G.sig = ""; renderGuide();
  }
});
// the Optional extras fold keeps its state when the guide re-renders
document.getElementById("tab-guide").addEventListener("toggle", e => {
  if (e.target && e.target.dataset && e.target.dataset.gcgroup === "extras")
    G.extrasOpen = e.target.open;
  if (e.target && e.target.classList && e.target.classList.contains("gptech"))
    G.techOpen = e.target.open;
}, true);
document.getElementById("tab-guide").addEventListener("input", e => {
  // P4b: the consent sentence unlocks queue-add ONLY when typed exactly
  if (e.target && e.target.id === "g-a100-sentence") {
    a100().typed = e.target.value.trim() === IDENTITY_SENTENCE;
    G.sig = ""; renderGuide();
  }
});

// ---- glossary overlay (§5 core entries) ----
function openGlossary(entryId) {
  const bg = document.getElementById("glossary");
  bg.classList.add("open");
  const e = entryId && document.getElementById(entryId);
  if (e) { e.scrollIntoView({block: "start"});
           e.classList.remove("glflash"); void e.offsetWidth; e.classList.add("glflash"); }
  const c = document.getElementById("glossary-close"); if (c) c.focus();
}
function closeGlossary() { document.getElementById("glossary").classList.remove("open"); }
document.getElementById("glossary").addEventListener("click", e => {
  if (e.target.id === "glossary" || e.target.id === "glossary-close") closeGlossary();
});
document.addEventListener("keydown", e => {
  if (e.key === "Escape" &&
      document.getElementById("glossary").classList.contains("open"))
    closeGlossary();
});

// ---- P50 'more detail' info sheets (task 50) ----
// The four guide links into the Advanced views no longer throw Simple-mode
// users into the expert UI. Each opens a read-only sheet (same overlay
// pattern as #glossary) that says what the view shows and WHY an expert
// looks there; the footer's 'Open Advanced mode' is the ONLY thing there
// that can change the mode, and it is the user's deliberate hand. Opening
// persists nothing (no ga100.mode touch, no new state machine). Copy below
// is derived from what those tabs actually render — Explorer: status +
// verdict, feature inventory (fuse-array + live readout decode), GPC/FBP
// floorsweep, TPC map, shadow registers, fuse rows 0-487, interpretation
// log, hex window; Glitch: target picker, burn placement policy + FF map,
// read-only row probe + preview, master burn plan incl. rebrand queue,
// fixed-v_dip vs adaptive-3D controls — honest and read-only.
const DSHEET_VIEW = {
  rawdump: {
    title: "Inside the Fuse Explorer — for context",
    intro: "The Explorer is the console's read-only X-ray of your card — everything the guide's numbers were derived from. Nothing there changes anything.",
    rows: [
      ["Status & Diagnosis", "what the console sees right now, plus its plain verdict."],
      ["Feature inventory", "every unlockable feature decoded from the physical fuse array and the live option/repair readouts."],
      ["Silicon topology & TPC map", "which GPC/TPC blocks are active, which are floorswept but recoverable, which are dead silicon."],
      ["Fuse rows 0–511", "the raw rows behind the friendly numbers — one line each, searchable."],
      ["Shadow registers · interpretation log · hex window", "the raw readouts an expert cross-checks against."]],
    why: "to verify the receipts — the live fuse rows the guide already summarised for you." },
  // task 163 (owner ruling): the feature sheet is the MINIMAL detail
  // sheet — name, one plain line, location table, status, source tag,
  // permanence warning, report line (dsMiniSheet below). The old
  // article-length intro/gloss/rows/why copy is REMOVED from this sheet;
  // the deep detail lives ONLY in the full report (unchanged).
  advfeat: { title: "Feature detail" },
  advhunt: {
    title: "Inside the Glitch console — for context",
    intro: "The Glitch & Burn console is the expert workbench around the same hunt the guide runs for you. It stays read-only until someone arms a burn.",
    // task 98 (rev-87 P5): first-use glossary lines, in-sheet, only in
    // the sheet that uses the terms. Grounded: a dip is the microsecond
    // power drop the guide's own step-4 copy describes; v_dip is its depth
    // in mV (the dip-strategy controls); Goldilocks is the burn-ready state
    // the arm gate checks; arming is the deliberate unlock the read-only
    // rule above refers to.
    gloss: "More words on this page, explained once: Goldilocks = the card's ready-to-burn state — burns happen only while the card sits in it. dip = a microsecond drop in the card's power that opens that window; v_dip is the dip's depth, in millivolts. arm = deliberately unlocking the burn controls — until someone arms a burn, everything here stays read-only.",
    rows: [
      ["Target picker", "which GPU gets dipped, and whether it sits in the Goldilocks state that burns require."],
      ["Burn placement policy & FF map", "the full ruleset: blank rows only, the IFF terminator, budgets, corrections."],
      ["Row probe & preview", "a read-only decode of any single row burn before it is armed."],
      ["Dip-strategy controls", "where the fixed v_dip sweep lives — slower, may never converge; the guide always uses adaptive 3-way search."],
      ["Master burn plan", "the full unlock as one deduplicated queue."]],
    why: "to hand-tune the dip strategy or read the burn policy in full — the guide's adaptive hunt needs none of it." },
  advrebrand: {
    title: "Inside the Glitch console — the rebrand queue",
    intro: "The Master burn plan already includes the A100 ID (0x20B5). At its foot you can type a different ID, which then takes the A100 ID's place in the queue.",
    gloss: "arm = deliberately unlocking the burn controls — nothing burns until someone arms a burn.",
    rows: [
      ["Device ID rows", "the plan rows that write the A100 ID: the same two records the guide's Become-an-A100 stage burns."],
      ["Use a different device ID", "swaps those two records for an ID you type. The card then needs a VBIOS made for that ID."]],
    why: "to see the rebrand records land in the waiting list before anything is armed — the consented Become-an-A100 stage performs the same burns behind its own gates." },
};
let DSHEET_LAST = null;   // {act, feat, focusEl, y} — transient only, never persisted
// ---- task 71: the sheet TEACHES the burns it points at ------------------
// (rev-70 contract, rev-71 build). Six sections per explainer
// card. The FIRST card carries the literal ids #ds-what #ds-row
// #ds-values #ds-source #ds-timeline #ds-why; every card ALSO carries the
// alias [data-section='ds-...'] so ids stay unique in the document while
// the p70 probe counts any visible non-empty occurrence inside the sheet.
// ALL data-driven strings ride createElement + textContent — server text
// never touches innerHTML (the XSS rule of this sheet).
const DS_SEC_IDS = ["what", "row", "values", "source", "timeline", "why"];
const DS_SEC_TITLES = {what: "WHAT it is", row: "WHERE it lands (ROW)",
  values: "VALUES — current -> proposed",
  source: "SOURCE of the change-list",
  timeline: "TIMELINE — when it burns, and why then",
  why: "WHY it wins"};
const DS_GLOSS = "Words used below, explained once: burn = a permanent, " +
  "one-time write to the card's fuse memory (OTP = one-time-programmable: " +
  "each bit flips to 1 once and never back). word = one 32-bit value stored " +
  "in a fuse row — a plan proposes words, a burn writes them, and every " +
  "burned word is read back. FF rows = the card's table of " +
  "fuse records; new records append into blank rows of its burn zone. IFF = " +
  "a small instruction stream the card runs at boot, just after that " +
  "table. chain/block = coordinates inside the fuse array where the " +
  "planner writes words.";
// task 98 (rev-87 B2): kind-aware lead copy. The generic fuse-unlock
// sentence below is FALSE for the two non-silicon kinds: an identity
// rewrite frees no silicon, and a privilege retarget adds no capability by
// switching silicon on. Grounded in shipped semantics (docs/CONSOLE.md):
// devid = the consented identity stage burns the DEVID A/B pair so the card
// REPORTS as A100 80GB PCIe (0x20B5) — a software-visible change, verified
// by byte read-back of the identity rows; p2p = retargeted trap-13 IFF
// rows, whose inventory notes state verbatim that "Boot replay and
// functional peer access require hardware validation". A blocked kind
// shows the card's own refusal FIRST — no benefit copy before the reason.
const DS_KIND_LEAD = {
  devid: "Rewrites the card's identity so it reports as an A100-class device — a software-visible change: the same silicon behind a new name.",
  p2p: "Enables a board-level capability (GPU-to-GPU peer access) via retargeted fuse words — hardware validation required.",
};
const DS_KIND_GLOSS = {
  p2p: "Trap-13 is one of the card's boot-instruction rows; retarget means rewriting that existing row to point at a different routine — no new rows are added.",
};
const DS_KIND_WHY = {
  devid: "Everything that reads the card sees the new identity — the change lands in the identity rows themselves, not in extra silicon.",
  p2p: "GPUs can reach each other directly at the board level — once real-hardware testing confirms a clean start-up and cards working together.",
};
// task 202/205: the devid sheet's conditions — ALLSPARK §Part-4
// "DEVID A and B" (DEVIDB must match the chosen VBIOS — timing
// flexible, match mandatory; recommended: burn with Pass 1 before
// flashing). One line, rendered on every devid sheet face (picker
// card's mini sheet + the rebrand card's timeline + the rows copy).
const DS_DEVID_COND = "Identity conditions: DEVIDB must match the A100 VBIOS it runs — burn it with the main unlock before flashing (recommended) or as a separate final pass after the flash; DEVIDB is required for vGPU.";
// task 202: DEVIDA and DEVIDB as TWO SEPARATE value lines (the ecc
// sub-field split style) — word values from the inventory's own summary
// ("DEVIDA=20c2, DEVIDB=20c2 -> both 20b5"), honest in both states
// (proposed vs already at target). The rebrand-plan path (dsRebrandCard)
// renders the plan's own record words instead.
function dsDevidValueLines(f) {
  const m = String(f.summary || "").match(
    /DEVIDA=([0-9a-fA-F]+),\s*DEVIDB=([0-9a-fA-F]+)\s*->\s*both\s+([0-9a-fA-F]+)/);
  if (m) {
    const t = m[3].toUpperCase();
    const line = (nm, cur) => nm + ": 0x" + cur.toUpperCase() + " -> 0x" + t +
      (cur.toUpperCase() === t ? " (already at target)" : " (proposed)");
    return [line("DEVIDA", m[1]), line("DEVIDB", m[2])];
  }
  return [(f.summary && dsHasArrow(f.summary) ? f.summary
           : "DEVIDA/DEVIDB current -> 0x20B5 identity") +
          " (proposed until the rebrand plan builds)"];
}
// task 182 (177 §4 + 185 CORRECTED WRITER TEXT): the ss_override sheet's
// NEVER line — it names FEAT_OVR_QUADRO 0x823808 + FUSE_QUADRO_WR_SEC,
// the two FEAT_OVR neighbours that stay OUTSIDE the allowlist by
// construction. FUSE_QUADRO_WR_SEC is copy here ONLY: it is read nowhere
// and gated never in the proposal contract (180 §2 / 185 HIT-B — the
// brief's "unreadable-state handling" phrasing was contradicted and is
// not implemented). Static client copy, like the permanence line.
const DS_NEVER_SS = "NEVER bundled with this burn: FEAT_OVR_QUADRO 0x823808 and the FUSE_QUADRO_WR_SEC 0x0082038c gate word — outside the allowlist by construction.";
function dsWhatLead(f) {
  if (f.status === "blocked")
    return "The card itself refuses this one: " + plain150All(f.blocked || "blocked") +
           " — reason first: nothing is placed or burned for it.";
  return DS_KIND_LEAD[f.name] || GCOPY[f.name] ||
    "This unlock frees part of the silicon the factory switched off.";
}
function dsEl(tag, cls, txt) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (txt !== undefined && txt !== null) e.textContent = String(txt);
  return e;
}
// task-109 MINOR: one client-side constant for the §Part-4 source label
// (mirrors service.py _FS_SPARK4 — the client cannot import the server
// constant, so it is declared once here instead of repeated per call site).
const DS_SPARK4 = "ALLSPARK.md §Part-4: the ordered burn";
function dsSec(host, id, lines, first) {
  // task-129d concision rule on sheet rows: the verdict-bearing sections
  // stay open; the WHY section is teaching prose — the same principle the
  // report got server-side: verdict visible, teaching one click deeper.
  // Nothing is removed: the section keeps its id/data-section hooks and
  // every line is in the DOM inside <details> (searchable, selectable).
  const collapse = id === "why";
  const box = dsEl("div", "glentry");
  if (collapse) {
    const det = dsEl("details", "glentry");
    det.setAttribute("data-section", "ds-why");
    det.setAttribute("data-collapsed", "1");
    if (first) det.id = "ds-" + id;
    const sum = dsEl("summary");
    sum.appendChild(dsEl("b", null, DS_SEC_TITLES[id] +
                         " — the teaching, one click deeper"));
    det.appendChild(sum);
    (Array.isArray(lines) ? lines : [lines]).forEach(t => {
      if (t === undefined || t === null || t === "") return;
      det.appendChild(dsEl("div", "gldef", t));
    });
    host.appendChild(det);
    return;
  }
  if (first) box.id = "ds-" + id;
  box.setAttribute("data-section", "ds-" + id);
  box.appendChild(dsEl("b", null, DS_SEC_TITLES[id]));
  (Array.isArray(lines) ? lines : [lines]).forEach(t => {
    if (t === undefined || t === null || t === "") return;
    box.appendChild(dsEl("div", "gldef", t));
  });
  host.appendChild(box);
}
function dsHex(n) { return "0x" + ((n >>> 0).toString(16).padStart(8, "0")); }
function dsHasArrow(s) { return /->|→/.test(String(s)); }
function dsPlan() { return G.plan && !G.planErr ? G.plan : null; }
function dsQRows(name) {
  const p = dsPlan();
  return p ? (p.queue || []).filter(e => featHas(e.feature, name)) : [];
}
// task-129d (130 row 8 — the server honours ?chip= but no caller sent
// it): ONE helper builds the selection-bound query for the OWN-history
// calls. Chip witness first (?chip= — the exact-match channel), the
// selected slot second (?bdf= — the serial-less events then arrive on
// the labelled legacy_events channel). Every caller of the chip-scoped
// view goes through here, so the guide and the queue pruner can never
// drift to different 'selections'.
function histSelQs() {
  const chip = (D && D.chip) || null, bdf = (D && D.bdf) || null;
  // 141 HIT-1: callers must know WHICH channel answered. ?chip= is
  // server-exact (every event positively attributed to this chip);
  // ?bdf= is SLOT history (burn_history_api keeps foreign
  // serial-tagged events inline and passes bdf-unstamped events
  // unconditionally). exact:false forbids wholesale folding downstream.
  if (chip) return {qs: "?chip=" + encodeURIComponent(chip), exact: true};
  if (bdf) return {qs: "?bdf=" + encodeURIComponent(bdf), exact: false};
  return {qs: "", exact: false};
}
function reportScopeQs() {
  // G12 (143 sweep): the save-forever report must ride the GUI's
  // selection, never the server's effective default slot: the selected
  // bdf ALWAYS, plus the live chip witness when we hold one — the
  // server pins the package to that chip and fail-closes (500 + JSON)
  // if the slot answers a different card. No witness: bdf-only query,
  // the report self-labels its chip exactly (old behaviour unchanged).
  const p = [], chip = (D && D.chip) || null;
  const bdf = guidePlanBdf() || (D && D.bdf) || null;
  if (chip) p.push("chip=" + encodeURIComponent(chip));
  if (bdf) p.push("bdf=" + encodeURIComponent(bdf));
  return p.length ? "?" + p.join("&") : "";
}
function dsHistOwn(h) {
  // task-128 W3: the chip-scoped OWN filter. A journal event is THIS
  // card's receipt only when it is positively attributed to it: a
  // matching serial, or (for legacy serial-less events) a matching
  // chip-ID key — never a bare row-number match (row addresses are
  // per-card).
  const mine = (D && D.serial) || null, chip = (D && D.chip) || null;
  return (h || []).filter(e => e && ((mine && e.serial === mine) ||
                                     (chip && e.chip && e.chip === chip)));
}
function dsReceipts(name) {
  // task-114b F4 (111) + task-128 W3: `all` counts journal events by
  // ROW NUMBER ALONE across every chip on the bench — the bench-wide
  // figure AT THE ROWS THIS PLAN LISTS, so it moves when the planned
  // row set moves (rev-128: 48 -> 54 the moment the block-8
  // merged write began landing at buffer row 302, whose 6 foreign
  // events joined the set; the journal itself never changed), NOT
  // only when new burns happen. `own` is the chip-scoped figure
  // (dsHistOwn) and moves only when this card itself burns. Counts
  // stay derived from the server-served journal + server-reported
  // card identity (never a hardcoded number).
  const rows = new Set(dsQRows(name).map(e => e.row));
  if (!rows.size || !Array.isArray(G.hist)) return {all: 0, own: 0};
  const m = G.hist.filter(h => rows.has(h.row));
  return {all: m.length, own: dsHistOwn(m).length};
}
// task-114b F3 (111): the ROW-section listing was built FROM the change
// set — superseded by task 163: the minimal sheet's location table IS
// that listing now (one row per plan location, dsMiniLocs/dsMiniSheet);
// the standalone bench-record sentence is gone from the sheet (the full
// report keeps every word of it).
function dsStatusWord(s) {
  return s === "blocked" ? "not available on this card"
       : s === "at-target" ? "already unlocked" : "ready to burn";
}
function dsPassLine(f) {
  if (f.name === "p2p") {
    // task-114b L7 (113 M13): the note may only reference rows that
    // exist in the sheet's table. While the card refuses the feature
    // (no exact factory trap-13 WRITE_DW in its IFF window) the table
    // is empty — the pass line then states the refusal instead of
    // claiming a retarget of rows. When unblocked the two IFF retarget
    // rows ARE the table (iff-header + iff-data), so the row reference
    // matches the record.
    if (f.status === "blocked")
      return "Optional: this " +
        "card's refusal above is why its table has no rows — with no " +
        "exact factory boot-instruction write in its window nothing is " +
        "reworked.";
    return "Optional: it burns only when you select it, reworking the two " +
      "existing IFF rows this card's IFF window holds (the sheet's ROW " +
      "table lists them) at no slot cost.";
  }
  if (f.name === "devid") return "Burns in the same session as the rest; it must match the A100 VBIOS you flash.";
  return "Burns in one session with everything else you tick. " + (RECOMMENDED.includes(f.name) ? "" : REDSET[f.name] ? COST_RED : COST_YELLOW);
}
// Placement copy is told from the server's OWN semantics (review 83, M1):
// kind "direct" queue entries are in-place bit burns on native column rows
// (no zone slot); burn_zone is a DISPLAY heuristic that collapses to the
// canonical empty range when global_zone_empty is set — while it is
// collapsed, placement is phrased from the per-block blanks the layout doc
// describes (service.py ff_layout_from_occupied), never as containment
// "inside" the shown range.
function dsZoneNoun(L) {
  if (!L || !L.burn_zone)
    return "the blank-record area (the run of blank rows after the last " +
           "burned record)";
  if (L.global_zone_empty)
    return "blank rows chosen per block — after that block's own last " +
           "record (this card shows no single blank-record area, so the " +
           "shown range is a heuristic, not a place rows land)";
  return "the fuse-record area rows " + L.burn_zone[0] + "–" +
         L.burn_zone[1] + " (" + L.free_in_zone + " blank now" +
         // task-150: the spare-rows story, plain: an old placement rule's
         // headroom (not a hardware limit), used only under strict rules.
         (L.buffer > 0 && L.burn_zone[0] - 1 > L.last_occupied
           ? "; up to " + L.buffer + " spare rows just after the last boot " +
             "record (" + (L.last_occupied + 1) + "–" +
             (L.burn_zone[0] - 1) + ") may also be used — that spare " +
             "space exists for an old placement rule, not a hardware " +
             "limit, and it is used only under strict placement rules"
           : "") + ")";
}
function dsRowLines(f) {
  const zone = dsZoneNoun(G.layout);
  const out = [];
  const qs = dsQRows(f.name);
  const ap = qs.filter(e => e.kind !== "direct");
  const dr = qs.filter(e => e.kind === "direct");
  if (ap.length) out.push("This plan burns it at row " +
    ap.map(e => e.row).join(", row ") + " — appended into " + zone + ".");
  if (dr.length) out.push("In-place on its native column rows " +
    dr.map(e => e.row).join(", ") + " — those rows already exist; the " +
    "plan changes bits inside them, no zone slot is consumed.");
  const cols = (f.fields || []).filter(x => x.row != null);
  if (cols.length) out.push("Native column bits: " + cols.map(c =>
    "row " + c.row + " bit " + c.bit +
    " (redundant copy at row " + (c.row + 1) + ")").join("; ") + ".");
  const chainf = (f.fields || []).filter(x => x.chain != null);
  if (chainf.length) {
    // task 150: plain names for the planner's field roles; every bit
    // position and width from the original line survives.
    const role150 = nm => nm === "gpc" ? "the core-group switch"
      : nm === "pes" ? "the processing-unit switches"
      : /^tpc\d*$/.test(nm) ? "the core switches"
      : /^reconfig\d*$/.test(nm) ? "the reconfiguration switches"
      : "the " + nm + " field";
    const chains = [...new Set(chainf.map(c => c.chain))];
    const byRole = {};
    for (const c of chainf) {
      const k = role150(c.name) + "|" + c.width + "|" + c.chain;
      (byRole[k] = byRole[k] || {role: role150(c.name), width: c.width,
        chain: c.chain, bits: []}).bits.push(c.start);
    }
    const groups = Object.values(byRole).map(g =>
      g.role + " at bit" + (g.bits.length > 1 ? "s" : "") + " " +
      g.bits.join("/") + " (" + g.width + " bits wide" +
      (chains.length > 1 ? ", chain " + g.chain : "") + ")");
    out.push("Its change-list touches " + groups.join("; ") +
      (chains.length === 1
        ? (chains[0] === 1 ? ", all in the first chain"
                           : ", all in chain " + chains[0])
        : "") + ".");
  }
  if (!qs.length) {
    if (f.status === "blocked") out.push("Nothing is placed for it — the " +
      "card itself refuses this one: " + (f.blocked || "blocked") +
      " (shown verbatim; no rows are ever assigned to a refused feature).");
    else if (f.name === "p2p") out.push("Reworks the two EXISTING " +
      "boot-instruction rows in place — no burn-zone rows consumed.");
    else if (f.name === "devid") {
      out.push("The identity pair's rows are picked from the live layout " +
        "when the plan is built — merged into one queue they sit at their " +
        "own FF rows (chain 2, blocks 37/38), ahead of the IFF macros " +
        "that burn last; as their own identity pass they queue last.");
      // task 202/205: the verbatim identity conditions ride the rows copy
      // too (ALLSPARK §Part-4 "DEVID A and B").
      out.push(DS_DEVID_COND);
    }
    else if (cols.length) out.push("No plan yet: these bits burn IN PLACE " +
      "on the native column rows listed above when a plan compiles — no " +
      "zone slot is consumed.");
    else out.push("No plan yet: the exact positions are chosen when a " +
      "plan is built — new records are added at the end of " + zone + ".");
  }
  return out;
}
function dsValuesLines(f) {
  if (f.status === "blocked") {
    return ["No values to show — the card itself refuses this one: " +
            (f.blocked || "blocked") +
            " (shown verbatim; nothing is invented for it)."];
  }
  const p = dsPlan();
  const out = [];
  if (p) {
    (p.records || []).filter(r => featHas(r.feature, f.name)).slice(0, 6)
      .forEach(r => out.push("row " + r.row + ": " + dsHex(r.before) +
                             " -> " + dsHex(r.after) + " (planned)"));
    (p.column_records || []).filter(c => dsQRows(f.name).some(q =>
      q.kind === "direct" && q.row === c.row))
      .forEach(c => out.push("row " + c.row + " bit " + c.bit + ": " +
                             c.before + " -> " + c.after +
                             " (native column, planned)"));
    if (f.name === "p2p") (p.iff_patches || []).forEach(pl =>
      out.push("existing IFF row " + pl.row + ": " + dsHex(pl.before) +
               " -> " + dsHex(pl.after) + " (retarget, planned)"));
  }
  if (f.name === "devid" && !out.length) {
    // task 202: DEVIDA and DEVIDB as TWO SEPARATE value lines even
    // before a plan compiles (the ecc sub-field split style) — the
    // inventory's own summary carries both fields' words. With a plan
    // the record lines above already split the pair per row.
    dsDevidValueLines(f).forEach(l => out.push(l));
  }
  const sum = String(plain150Scrub(f.summary || ""));
  if (!out.length && sum) out.push(sum + (f.status === "available"
    ? " (proposed — exact fuse values are worked out when a plan is built)" : ""));
  if (f.status === "at-target") out.push("Already at target — no values " +
    "left to change on this card.");
  if (!out.some(dsHasArrow)) out.push("current state -> target state " +
    "(exact words proposed by the plan)");
  return out;
}
function dsWhyLines(f) {
  const out = [f.status === "blocked"
    ? "No win to claim yet — the card itself refuses this one: " +
      (f.blocked || "blocked") + "."
    : DS_KIND_WHY[f.name] || GCOPY[f.name] ||
      "Unlocks capability the factory fuse left switched off."];
  out.push("Verification story: after a cold restart the console reads the " +
    "burned rows back byte for byte and compares them with the plan — a " +
    "matching read is the receipt.");
  const rc = dsReceipts(f.name);
  // task-114b F4 (111) + task-128 W3: both numbers carry their SCOPE
  // label — the bench-wide total is counted by row number alone (it
  // tracks the planned row set), the own figure is chip/serial-scoped.
  if (rc.all > 0) out.push(rc.all + " verified burn receipt(s) at these " +
    "row numbers across bench records — counted by row number alone " +
    "(row addresses are per-card: other cards' burns share the " +
    "numbering and unattributed legacy events count into this figure, " +
    "so it moves when the plan's row list moves, not only when new " +
    "burns happen). This card: " + rc.own + " at its own rows" +
    " (serial/chip-ID attributed)" +
    (rc.own ? "" : " — every listed receipt belongs to another card") +
    ".");
  return out;
}
function dsFeatCard(f, first, opened) {
  const card = dsEl("div", "ds-feat" + (opened ? " gc-on" : ""));
  card.setAttribute("data-feat", f.name);
  card.appendChild(dsEl("div", "ds-feat-h", plain150Scrub(f.label) + " — " +
                        dsStatusWord(f.status)));
  const secs = {
    what: [dsWhatLead(f)]
           .concat(DS_KIND_GLOSS[f.name] ? [DS_KIND_GLOSS[f.name]] : [])
           .concat(["Technical detail: " + plain150Scrub(f.summary || f.label)]),
    row: dsRowLines(f),
    values: dsValuesLines(f),
    source: (f.source && f.source.length ? f.source.map(plain150Scrub)
             : [DS_SPARK4]),
    timeline: [dsPassLine(f)],
    why: dsWhyLines(f),
  };
  DS_SEC_IDS.forEach(id => dsSec(card, id, secs[id], first));
  return card;
}
function dsStepCard(title, secs, first) {
  const card = dsEl("div", "ds-feat");
  card.appendChild(dsEl("div", "ds-feat-h", title));
  DS_SEC_IDS.forEach(id => dsSec(card, id, secs[id] || [], first));
  return card;
}
function dsHuntSteps(first) {
  const L = G.layout, p = dsPlan();
  const N = (G.inv && G.inv.free_rows) || 0;
  const g = DS_DATA.glitch;
  let f = !!first;
  const card = (title, secs) => {
    const c = dsStepCard(title, secs, f); f = false; return c;
  };
  const zoneReal = !!(L && L.burn_zone && !L.global_zone_empty);
  const zone = dsZoneNoun(L) + (zoneReal
    ? "; SM zone and revert zone are the reserved sub-ranges the layout " +
      "reports"
    : "");
  const qLines = [];
  if (p && (p.queue || []).length) {
    const ap = p.queue.filter(e => e.kind !== "direct");
    const dr = p.queue.filter(e => e.kind === "direct");
    if (ap.length) qLines.push("Your plan queues rows " +
      ap.map(e => e.row).join(", ") + " — appended into " + zone + ".");
    if (dr.length) qLines.push("Native-column rows " +
      dr.map(e => e.row).join(", ") + " burn in place inside their " +
      "existing rows — no zone slot consumed.");
  }
  return [
    card("Step 1 — Burn placement (where records land)", {
      what: ["The rules for where a new fuse record may be written: blank " +
             "rows only, in row order, one record per changed block — the " +
             "controller replays records in row order and the last record " +
             "per block wins."],
      row: ["New records land in " + zone + "." +
            (L ? " Last occupied record row: " + L.last_occupied + "." : "")],
      values: [p ? p.summary.free_rows + " free slots -> " +
                  p.summary.free_rows_after + " left after this plan (" +
                  p.summary.rows_consumed + " spent)"
                : N + " free slots -> 0 spent (nothing planned yet)"],
      source: ["The console's own burn-placement policy, enforced on every " +
               "burn path (docs/CONSOLE.md, §The Master burn plan / " +
               "burn policy)"],
      timeline: ["Decided when a plan is compiled — before anything arms; " +
                 "no row is written until the burn gate passes."],
      why: ["Placement keeps every record reversible up to the arm and " +
            "replayable at boot — the read-back after a cold restart " +
            "proves the card agrees, row for row."],
    }),
    card("Step 2 — Dip strategy (the glitch hunt)", {
      what: ["The voltage dips that let the tool read and program fuses " +
             "while the driver is off: a fixed sweep, or the adaptive " +
             "3-dimensional search the guide always runs."],
      row: ["Not a fuse row — the hunt runs BEFORE any row is written; the " +
            "burn it wins then lands in " + zone + "."],
      values: [g && g.params && g.params.v_dip != null
        ? "fixed v_dip sweep (" + g.params.v_dip + " mV echoed live) -> " +
          "adaptive 3-way search (the guide's default)"
        : "fixed v_dip sweep -> adaptive 3-way search (the guide's default)"],
      source: ["The adaptive hunt design (docs/ADAPTIVE.md); the live " +
               "parameters echo from the campaign status endpoint"],
      timeline: ["Before each burn campaign — a stable glitch window must " +
                 "exist first; nothing burns mid-hunt."],
      why: ["The adaptive search converges where fixed sweeps stall, and " +
            "the hunt log records the winning window as evidence."],
    }),
    card("Step 3 — Master burn plan (one deduplicated queue)", {
      what: ["The full unlock compiled into ONE queue: shared rows are " +
             "written once, order is fixed by the pass rules."],
      row: qLines.length ? qLines
        : ["Rows come from blank rows only, chosen when the plan compiles — " +
           zone + ", never over an existing record."],
      values: [p ? "selected features -> " + p.queue.length +
                  " queue entries (" + p.summary.rows_consumed +
                  " of " + p.summary.free_rows + " slots)"
                : "everything the card allows -> one deduplicated queue"],
      source: ["master plan: docs/CONSOLE.md §'Advanced unlocks'"],
      timeline: ["One burn session for everything you tick, then a cold restart to verify."],
      why: ["Fewest burns for the widest unlock — every queued word is " +
            "read back byte-for-byte after the cold restart."],
    }),
  ];
}
function dsRebrandCard(invDevid) {
  const recs = (DS_DATA.rebrand && DS_DATA.rebrand.records) || [];
  const f = invDevid || {name: "devid", label: "DEVID (identity)",
                         status: "available", summary: "", source: [],
                         fields: []};
  const card = dsEl("div", "ds-feat");
  card.setAttribute("data-feat", "devid-stage");
  card.appendChild(dsEl("div", "ds-feat-h",
                        "Become-an-A100 identity stage — the rebrand pair"));
  const secs = {
    what: ["The last burn: the DEVID A/B pair that retires the current " +
           "device id and writes the A100 80GB PCIe identity (0x20B5) " +
           "into the card's identity fields, permanently."],
    row: recs.length
      ? recs.map(r => "row " + r.row + " — " + r.label)
      : ["The pair's rows are picked from the live layout when the " +
         "rebrand plan builds — as their own identity pass they queue " +
         "last; merged into one queue they sit at their own FF rows, " +
         "always ahead of the IFF macros that burn last."],
    values: recs.length
      // task 202: DEVIDA and DEVIDB as two SEPARATE value lines with the
      // plan's own word values (the ecc sub-field split style).
      ? recs.map(r => r.label + " — word 0x" +
          ((r.value >>> 0).toString(16).toUpperCase()).padStart(8, "0") +
          " (row " + r.row + ")")
      : dsDevidValueLines(f),
    source: (f.source && f.source.length ? f.source.map(plain150Scrub)
             : [DS_SPARK4 + " — 'DEVID A and B'"]),
    timeline: ["Identity stage — recommended: burn with the main unlock (one session, one glitch attempt total), or as its own final pass; a card should wear the new name only once it is known-good.",
               // task 202/205: the verbatim identity conditions (ALLSPARK
               // §Part-4 "DEVID A and B").
               DS_DEVID_COND],
    why: ["The card enumerates as an A100 80GB PCIe (0x20B5). Verified " +
          "by byte read-back of both identity rows after a cold " +
          "restart" +
          // task-114b F4 + task-128 W3: same split as dsWhyLines —
          // bench-wide total counted by row number alone vs this
          // card's own chip/serial-scoped count (row numbers are
          // per-card).
          (Array.isArray(G.hist) && G.hist.length
            ? "; receipts overall: " + G.hist.length +
              " verified burn receipt(s) across bench records " +
              "(row addresses are per-card, counted by row number " +
              "alone), " + dsHistOwn(G.hist).length +
              " from this card's own serial/chip-ID" : "") + "."],
  };
  DS_SEC_IDS.forEach(id => dsSec(card, id, secs[id], false));
  return card;
}
let DS_DATA = {act: "", feat: "", layout: null, rebrand: null,
               glitch: null, inv: null, sheet: null};
function dsFeatList() {
  let fs = (DS_DATA.inv && DS_DATA.inv.features) || invFeatures();
  return fs;
}
// ---- task 163: the MINIMAL detail sheet (owner ruling) ------------------
// (supersedes the task-71/105 teach-with-prose sheet for the 'more
// details' feature sheet). 'more details' used to open article-length
// content; a beginner can't use it and doesn't want it. The sheet is now
// ONLY, in order:
//   (1) the feature name (title bar) + ONE plain line what the burn does
//       for THIS card — the picker's own benefit copy, kind-aware, the
//       card's refusal FIRST when it refuses (the task-98 B2 doctrine);
//   (2) a small table — one row per burn location: location (row) and
//       now -> after in the payload's own plain cell values, UNABRIDGED
//       (every location the plan lists, never truncated);
//   (3) the status line from the EXISTING chip-scoped truth source
//       (guideHistMine — the 141/142 fail-closed OWN-receipts view):
//       'Not burned yet on this card' / 'Burned and verified — <date>' /
//       'Burned, not verified — re-read the card';
//   (4) ONE source tag mapped from the existing provenance values —
//       'Verified', 'Field-tested', 'Untested' or 'Calculated' (task 168
//       ladder + task-228 survival tier + task-230b production map; no
//       code paths, no file names reach the sheet);
//   (5) the ONE permanence warning line;
//   (6) 'Full technical detail: download the report.' — the deep detail
//       lives ONLY in the full report (unchanged).
// Timelines, decoder explanations, why-it-wins blocks, per-row impact
// paragraphs, glossary repeats and FAQ-style prose are REMOVED from this
// sheet. The payload keeps every field (the suite pins them at the API
// level); the GUI simply stops rendering them here. All strings ride
// textContent/createElement — server text never touches innerHTML.
function dsMiniSheetOf(feat) {
  return DS_DATA.sheet && DS_DATA.sheet.name === feat &&
         !DS_DATA.sheet.error ? DS_DATA.sheet : null;
}
function dsMiniInvF(feat, sh) {
  // the inventory entry when loaded; otherwise the payload's own
  // label/status/blocked (the sheet renders from either — never blank).
  const invF = dsFeatList().find(x => x.name === feat);
  if (invF) return invF;
  return {name: feat, label: (sh && sh.label) || feat,
          status: (sh && sh.status) || "available",
          summary: (sh && sh.summary) || "",
          blocked: (sh && sh.blocked) || "",
          source: (sh && sh.sources) || [], fields: []};
}
function dsMiniTitle(feat) {
  return plain150Scrub(dsMiniInvF(feat, dsMiniSheetOf(feat)).label) || feat;
}
// The burn locations for the STATUS and SOURCE lines (task 166b: the
// LOCATION TABLE no longer rides this — it renders the sheet payload's
// OWN rows, see dsMiniTable): the plan's queue entries for this feature —
// each queue entry IS one location (row + word). UNABRIDGED: every entry,
// never truncated. Each entry carries its payload row (the hex/bits
// cell values) when the payload matches. No plan yet: the payload rows
// that already carry a row number (column/IFF words) are the known
// locations; FF rows are chosen when a plan is built.
function dsMiniLocs(feat, sh) {
  const rows = (sh && sh.rows) || [];
  const p = dsPlan();
  if (p) {
    const out = [];
    (p.queue || []).filter(e => featHas(e.feature, feat)).forEach(e => {
      let r = null, rec = null;
      if (e.kind === "ff") {
        rec = (p.records || []).find(x => x.row === e.row) || null;
        if (rec)
          r = rows.find(x => x.key === "ch" + rec.chain + "b" + rec.block) || null;
      } else {
        r = rows.find(x => x.row === e.row) || null;
      }
      out.push({row: e.row, r: r, rec: rec, changed: true});
    });
    return out;
  }
  return rows.filter(r => r.row !== null && r.row !== undefined)
             .map(r => ({row: r.row, r: r, rec: null,
                         changed: r.before !== r.after}));
}
// (3) The status line — the EXISTING chip-scoped truth source:
// guideHistMine() (the 141/142 fail-closed OWN-receipts view: verified
// events positively attributed to THIS card, never a bare row-number
// match). This card's known burn locations = the plan's queue rows for
// the feature (or, before a plan, the payload rows that already carry a
// row number). No own receipts there -> not burned yet; every location
// verified -> burned and verified with the newest receipt's date; a
// partial set -> the record needs a re-read before it can say more.
// (An at-target feature with no plan and no row-numbered payload rows
// has no known location to attribute receipts to — 'not burned yet' is
// the honest default; the picker card carries the at-target state.)
function dsMiniStatus(feat) {
  const sh = dsMiniSheetOf(feat);
  const locs = dsMiniLocs(feat, sh).map(l => l.row);
  const own = guideHistMine().filter(e => locs.includes(e.row));
  if (!locs.length || !own.length) return "Not burned yet on this card";
  const covered = new Set(own.map(e => e.row));
  if (locs.every(r => covered.has(r))) {
    const last = own.map(e => String(e.ts || "")).filter(Boolean).sort().pop();
    return "Burned and verified" + (last ? " — " + last.slice(0, 10) : "");
  }
  return "Burned, not verified — re-read the card";
}
// ---- task 227a: ONE provenance language (owner rulings task-105 +
// task-168 + the 2026-12-09 simplification) ------------------------------
// task 228 (OWNER RULING 2026-12-16): the ladder gains the survival-tested
// class — "if we have burned it on any gpu and it has not bricked it then
// it should be deemed as a successful test" — and every chip reads as
// plain English for a first-time user.
// Every VISIBLE provenance/confidence word in the console rides THIS
// shared mapper — no face may render a raw server token as a chip or in
// prose. The four human source strings are exactly the dsMiniSource
// vocabulary; the rank ladder is the task-168 ladder EXTENDED with the
// TESTED_ANY tier, SHARED VERBATIM, so no face can ever upgrade a weaker
// provenance. Raw evidence names (bench-record ids, journal/dump names,
// batch labels) are MACHINE vocabulary: they survive ONLY in title=
// tooltips (audit-on-hover) and in the report zip — never in visible text.
// 'batch2-tested ...' is another bench's tested word: under the owner
// ruling 2026-12-16 it maps to the TESTED_ANY chip 'Burned on a real
// card — it survived' (the raw badge name it used to render is retired).
// Ladder (worst decides): TESTED_BENCH (burned HERE + read-back verified)
// > TESTED_ANY (burned on any real card, survived — cross-serial dump
// evidence) > GUIDE_ONLY (never burned anywhere) > own readings.
// task 230 (OWNER RULING 2026-12-16): every chip states a FACT true for
// ANY user on ANY machine — no 'our bench'/'THIS bench' wording ships to
// third parties. task-230b FINAL production map (owner ruling: single-word
// evidence-class chips; the raw evidence stays in title=/.prov-raw):
// 'Proven on our bench — verified after burning' -> 'Verified'; 'Burned on
// a real card — it survived' -> 'Field-tested'; 'From the unlock guide —
// never burned yet' -> 'Untested'; "Worked out from this card's own
// readings" -> 'Calculated'. The 230-lane intermediates ('Verified — burned
// here and confirmed', '…burned on another card that survived', 'no burn
// on record', "Derived from this card's own readings") render NOWHERE.
const PROV_HUMAN = ["Verified", "Field-tested", "Untested", "Calculated"];
// task 230: one color class per ladder rung (legend + table share these).
const PROV_CLASS = ["vhere-tag", "velse-tag", "guide-tag", "derived-tag"];
function provRank(s) {
  s = String(s || "");
  // task 228: batch2-tested words are TESTED_ANY under the survival
  // ruling (burned on real cards that came back working) — the raw
  // batch token stays verbatim in the tooltip, never a visible badge.
  return /^verified burn — /.test(s) ? 0
    : (/^burned-anywhere survived — /.test(s) || /^batch\d+-tested/.test(s)) ? 1
    : /^ALLSPARK\.md/.test(s) ? 2 : 3;
}
function provChipText(raw) { return PROV_HUMAN[provRank(raw)]; }
// chip html: human words visible, the raw evidence token in the tooltip.
function provChipHtml(raw) {
  const s = String(raw || "");
  return `<span class="tag ${PROV_CLASS[provRank(s)]}" title="${esc(s)}">` +
    `${esc(provChipText(s))}</span>`;
}
// (4) ONE source tag mapped from the EXISTING provenance values — the
// raw strings (file names, bench-record names) never reach the sheet.
// Task-168 owner ruling (SOURCE-TAG HONESTY), extended by the task-228
// survival ruling: 'Proven on our bench — verified after burning' is
// ONLY for a dump-backed verified bench burn record (src starting
// 'verified burn — '); words burned on ANY real card that survived the
// burn (src starting 'burned-anywhere survived — ', cross-serial dump
// evidence) get the TESTED_ANY chip; words whose provenance is the unlock
// guide alone (src starting 'ALLSPARK.md') get the GUIDE_ONLY chip — the
// guide documents them, but no card has ever been burned with them.
// Anything planner-derived (worked out from this card's own readings) —
// or an unknown provenance, fail-closed — -> the honest last chip.
// MIXED provenance across the feature's changed rows fails CLOSED to the
// LEAST-verified chip present (bench > survived-anywhere > guide >
// planner-derived).
function dsMiniSrcList(feat) {
  const sh = dsMiniSheetOf(feat);
  let srcs = dsMiniLocs(feat, sh).filter(l => l.changed)
    .map(l => l.r && l.r.src).filter(Boolean);
  if (!srcs.length && sh && (sh.sources || []).length)
    srcs = sh.sources.slice();
  if (!srcs.length) {
    const invF = dsMiniInvF(feat, sh);
    srcs = (invF.source && invF.source.length) ? invF.source.slice()
                                               : [DS_SPARK4];
  }
  return srcs;
}
function dsMiniSource(feat) {
  // provenance rank: 0 = verified bench burn (dump-backed), 1 = burned
  // on a real card + survived (task-228), 2 = unlock guide only,
  // 3 = planner-derived or unknown (fail-closed). The sheet's tag is the
  // rank of the WORST provenance among the feature's changed-row sources.
  const rank = provRank;
  const srcs = dsMiniSrcList(feat);
  // fail-closed to the least-verified tag present (task-168 rule c);
  // an empty source list (unreachable — the chain above always lands
  // at least DS_SPARK4) also fails closed to the planner-derived tag.
  const worst = srcs.length ? Math.max.apply(null, srcs.map(rank)) : 3;
  return PROV_HUMAN[worst];
}
// (2) The location table — task 166b (owner ruling: the sheet renders
// ITSELF): ONE row per the sheet payload's OWN rows (sh.rows — the
// feature's recipe words with this card's live before -> after values),
// UNABRIDGED, never truncated, NO plan-queue dependency (the plan picks
// THIS card's landing rows when it is built; the payload rows are the
// feature's known words either way — the 9+ sheets that used to wait on
// a plan now render their own rows). The cell format is exactly the one
// the plan-driven table used: location label | hexBefore -> hexAfter ·
// bits. The label is the payload row's own identity: its row number when
// it carries one (column/IFF words — this card's live rows), else the
// verified-landing bench row (recrow, the _FS_ROWS facts), else the
// payload's chain-block name. Empty state ONLY when the payload carries
// zero rows — and then only the honest reason from the payload: the
// card's refusal when it refuses the feature, 'Nothing to burn —
// already set on this card' otherwise (the plan-waiting sentence is GONE
// — a sheet never waits on a plan for its own words). The task-164
// readable .dsminihint styling and the .ds-improw wrapper (task-150
// corpus exclusion) carry over.
function dsMiniLocLabel(r) {
  if (r.row !== null && r.row !== undefined) return "row " + r.row;
  if (r.recrow !== null && r.recrow !== undefined) return "row " + r.recrow;
  return r.name || r.key || "?";
}
function dsMiniTable(host, feat, sh) {
  const wrap = dsEl("div", "ds-improw");
  wrap.id = "ds-table";
  const invF = dsMiniInvF(feat, sh);
  const rows = (sh && sh.rows) || [];
  if (rows.length) {
    const tb = document.createElement("table");
    tb.className = "dsmini";
    const hr = document.createElement("tr");
    ["Location", "Now -> After"].forEach(h => {
      const th = document.createElement("th");
      th.textContent = h;
      hr.appendChild(th);
    });
    tb.appendChild(hr);
    rows.forEach(r => {
      const tr = document.createElement("tr");
      const td1 = document.createElement("td");
      td1.textContent = dsMiniLocLabel(r);
      const td2 = document.createElement("td");
      td2.textContent = r.hexBefore + " -> " + r.hexAfter +
        (r.bits ? " · " + r.bits : "");
      tr.appendChild(td1);
      tr.appendChild(td2);
      tb.appendChild(tr);
    });
    wrap.appendChild(tb);
  } else if (invF.status === "blocked") {
    // the card refuses this feature — the table's honest empty state is
    // the refusal (the plain line above carries the verbatim reason);
    // never a plan-waiting sentence.
    wrap.appendChild(dsEl("div", "dsminihint",
      "No burn locations — the card refuses this one."));
  } else if (sh) {
    // payload loaded and it carries no rows: there is NOTHING to burn —
    // the card already holds every word this feature would write (the
    // at-target state). The brief's exact honest line, task-164 period
    // doctrine; never a plan-waiting sentence.
    wrap.appendChild(dsEl("div", "dsminihint",
      "Nothing to burn — already set on this card."));
  }
  // sh == null (payload still loading or errored): no sentence — the
  // re-render lands with the payload; an empty wrapper is the honest
  // state, and the plan-waiting sentence is gone for good.
  host.appendChild(wrap);
}
// The sheet body: the six items of the owner ruling, in order, and
// NOTHING else. Item (1)'s feature name rides the title bar (set by
// renderDSheet); this is item (1)'s plain line. The footer's 'Open
// Advanced mode' button + the report line are item (6)'s two halves.
function dsMiniSheet(body, feat) {
  const sh = dsMiniSheetOf(feat);
  const invF = dsMiniInvF(feat, sh);
  // (1) ONE plain line — the picker's own benefit copy, kind-aware; a
  // refused feature shows the card's OWN refusal first (no benefit copy
  // before the reason — the task-98 B2 doctrine). Task 164: rendered as
  // a normal readable text paragraph in body-text color — the old
  // .glentry box + gray .gldef read as a disabled text input.
  const what = dsEl("p", "dsminip", dsWhatLead(invF));
  what.id = "ds-plain";
  body.appendChild(what);
  // (2) the location table — UNABRIDGED, one row per burn location.
  dsMiniTable(body, feat, sh);
  // (3) the status line — the chip-scoped truth source.
  const st = dsEl("div", "dsmini-line");
  st.id = "ds-status";
  st.textContent = dsMiniStatus(feat);
  body.appendChild(st);
  // (4) ONE source tag. 227a: the visible words are the mapper's; the
  // raw evidence tokens ride the tooltip (audit-on-hover, textContent
  // unchanged — the p70 source-tag legs pin the visible line only).
  const sr = dsEl("div", "dsmini-line");
  sr.id = "ds-source-tag";
  sr.textContent = "Source: " + dsMiniSource(feat);
  sr.title = "Evidence: " + dsMiniSrcList(feat).join(" · ");
  body.appendChild(sr);
  // (5) the ONE permanence warning.
  const pm = dsEl("div", "dsmini-line");
  pm.id = "ds-perm";
  pm.textContent = "Burns are permanent — values only ever flip one way.";
  body.appendChild(pm);
  // (5b) task 182: the ss_override sheet carries the NEVER line (177
  // §4 / 185) — the owner-ruling six items are untouched for every
  // OTHER feature; this one extra safety line rides ss_override only.
  if (feat === "ss_override") {
    const nv = dsEl("div", "dsmini-line");
    nv.id = "ds-never";
    nv.textContent = DS_NEVER_SS;
    body.appendChild(nv);
  }
  // (5b) task 202: the devid sheet carries the verbatim identity
  // conditions (ALLSPARK §Part-4 "DEVID A and B") — same one-extra-line
  // precedent as ss_override; the six owner-ruling items stay untouched
  // for every OTHER feature.
  if (feat === "devid") {
    const dv = dsEl("div", "dsmini-line");
    dv.id = "ds-devid-cond";
    dv.textContent = DS_DEVID_COND;
    body.appendChild(dv);
  }
  // (6) the report line — the deep detail's only home (the full report
  // is unchanged; the click rides the existing fullreport download).
  const rp = document.createElement("a");
  rp.className = "glink";
  rp.href = "#";
  rp.id = "ds-report";
  rp.textContent = "Full technical detail: download the report.";
  body.appendChild(rp);
}
// task 217: the collapsed engines card's sheet — each engine's OWN
// status/notes/rows. The owner-ruling six items ride this sheet once
// for the whole card: the benefit line (item 1), one section per engine
// carrying that engine's own status, verbatim inventory notes and its
// own sheet-payload rows (item 2, per engine), the permanence warning
// (item 5) and the report line (item 6). Every string rides
// textContent/createElement — server text never touches innerHTML.
function dsEnginesSheet(body) {
  const what = dsEl("p", "dsminip", GCOPY[ENGINE_CARD]);
  what.id = "ds-plain";
  body.appendChild(what);
  ENGINE_MEMBERS.forEach(m => {
    const invF = dsFeatList().find(x => x.name === m) || null;
    const sh = (DS_DATA.sheets || {})[m] || null;
    const sec = dsEl("div", "ds-eng");
    sec.id = "ds-eng-" + m;
    const status = invF ? invF.status : (sh && sh.status) || "";
    const statusWord = status === "blocked" ? "blocked by the card"
      : status === "at-target" ? "already unlocked on this card"
      : status === "available" ? "available" : "";
    const hd = dsEl("div", "dsmini-line");
    hd.textContent = (invF ? invF.label : m) +
      (statusWord ? " — " + statusWord : "");
    sec.appendChild(hd);
    if (invF && invF.status === "blocked") {
      // the card's OWN refusal, verbatim (reason first — task-98 B2)
      sec.appendChild(dsEl("div", "dsminip",
        "The card itself refuses this one: " +
        plain150All(invF.blocked || "blocked") +
        " — reason first: nothing is placed or burned for it."));
    }
    // the engine's OWN notes, verbatim from the inventory — every
    // per-engine note stays reachable in this sheet
    ((invF && invF.notes) || []).forEach(nt =>
      sec.appendChild(dsEl("div", "note", nt)));
    // the engine's OWN rows — the payload's own cell values, the same
    // honest empty states as the single-feature table (dsMiniTable)
    const wrap = dsEl("div", "ds-improw");
    const rows = (sh && sh.rows) || [];
    if (rows.length) {
      const tb = document.createElement("table");
      tb.className = "dsmini";
      const hr = document.createElement("tr");
      ["Location", "Now -> After"].forEach(h => {
        const th = document.createElement("th");
        th.textContent = h;
        hr.appendChild(th);
      });
      tb.appendChild(hr);
      rows.forEach(r => {
        const tr = document.createElement("tr");
        const td1 = document.createElement("td");
        td1.textContent = dsMiniLocLabel(r);
        const td2 = document.createElement("td");
        td2.textContent = r.hexBefore + " -> " + r.hexAfter +
          (r.bits ? " · " + r.bits : "");
        tr.appendChild(td1);
        tr.appendChild(td2);
        tb.appendChild(tr);
      });
      wrap.appendChild(tb);
    } else if (invF && invF.status === "blocked") {
      wrap.appendChild(dsEl("div", "dsminihint",
        "No burn locations — the card refuses this one."));
    } else if (sh) {
      wrap.appendChild(dsEl("div", "dsminihint",
        "Nothing to burn — already set on this card."));
    }
    sec.appendChild(wrap);
    body.appendChild(sec);
  });
  const pm = dsEl("div", "dsmini-line");
  pm.id = "ds-perm";
  pm.textContent = "Burns are permanent — values only ever flip one way.";
  body.appendChild(pm);
  const rp = document.createElement("a");
  rp.className = "glink";
  rp.href = "#";
  rp.id = "ds-report";
  rp.textContent = "Full technical detail: download the report.";
  body.appendChild(rp);
}
function renderDSheet(act, feat) {
  const v = DSHEET_VIEW[act];
  const body = document.getElementById("dsheet-body");
  while (body.firstChild) body.removeChild(body.firstChild);
  if (act === "advfeat") {
    // task 217: the collapsed engines card's sheet lists each engine's
    // OWN status/notes/rows — one section per member, the server's own
    // words (inventory entry + that engine's sheet payload). Every
    // other feature keeps the task-163 minimal sheet.
    if (feat === ENGINE_CARD) {
      document.getElementById("dsheet-title").textContent = ENGINE_LABEL;
      dsEnginesSheet(body);
      return;
    }
    // task 163: the MINIMAL detail sheet — the six items of the owner
    // ruling, in order, and nothing else. The feature name rides the
    // title bar; the body is the plain line + location table + status +
    // source tag + permanence warning + report line. Falls back to the
    // inventory entry alone until the server payload arrives.
    document.getElementById("dsheet-title").textContent = dsMiniTitle(feat);
    dsMiniSheet(body, feat);
    return;
  }
  // The OTHER sheets (rawdump / advhunt / advrebrand) keep their
  // task-50/71/98 structure untouched.
  body.appendChild(dsEl("div", "gldef", v.intro));
  body.appendChild(dsEl("div", "note", DS_GLOSS));
  if (v.gloss) body.appendChild(dsEl("div", "note", v.gloss));
  const ctx = dsEl("div", "glentry");
  ctx.appendChild(dsEl("b", null, "What the expert view shows"));
  v.rows.forEach(r => ctx.appendChild(dsEl("div", "gldef",
                                           r[0] + " — " + r[1])));
  body.appendChild(ctx);
  body.appendChild(dsEl("div", "gldef",
    "And what the burns themselves do, taught right here — feature by " +
    "feature / step by step:"));
  let first = true;
  if (act === "advhunt") {
    dsHuntSteps(first).forEach(c => body.appendChild(c));
    first = false;
  }
  const fs = dsFeatList();
  if (act === "rawdump") {
    const list = fs;   // every feature card, devid included (the raw view)
    if (!list.length) body.appendChild(dsEl("div", "gldef",
      "The inventory has not loaded yet — re-read it and open this sheet " +
      "again to see the per-feature teaching."));
    const withIds = first;   // only the FIRST card carries literal ids
    first = false;
    list.forEach((f, i) => body.appendChild(dsFeatCard(f, withIds && i === 0,
                                                       false)));
  }
  if (act === "advrebrand") {
    const devid = fs.find(x => x.name === "devid") || null;
    if (devid) body.appendChild(dsFeatCard(devid, first, false));
    first = false;
    body.appendChild(dsRebrandCard(devid));
  }
  if (act === "rawdump" && Array.isArray(G.hist) && G.hist.length) {
    body.appendChild(dsEl("div", "note", "Your journal holds " + G.hist.length +
      " verified burn event(s) on this machine — the Explorer is where an " +
      "expert re-reads their receipts."));
  }
  body.appendChild(dsEl("div", "note", "Why an expert looks: " + v.why +
    " You can leave Simple mode any time with the top-bar control; the " +
    "button below is that same choice, taken now."));
}
function dsFetch(act, feat) {
  DS_DATA = {act: act, feat: feat || "", layout: G.layout || null,
             rebrand: null, glitch: null, inv: invFeatures().length ? null
                                                                    : DS_DATA.inv,
             sheet: null, sheets: null};
  const bdf = typeof guidePlanBdf === "function" ? guidePlanBdf() : "";
  const q = bdf ? "?bdf=" + encodeURIComponent(bdf) : "";
  const aq = bdf ? "&bdf=" + encodeURIComponent(bdf) : "";
  const jobs = [];
  // task 105 (render side superseded by task 163): the feature sheet's
  // single payload — the minimal sheet renders ONLY its rows' hex/bits
  // cell values and the sources provenance; every other payload field
  // (impact/decoder/timeline/rivals/endState/lede) stays in the payload
  // and in the full report, never in this sheet.
  if (act === "advfeat" && feat === ENGINE_CARD) {
    // task 217: the collapsed engines sheet lists EACH engine's OWN
    // status/notes/rows — fetch every member's OWN sheet payload (the
    // server's words, never a UI-forked string).
    ENGINE_MEMBERS.forEach(m => jobs.push(gget("/api/feature/sheet?name=" +
      encodeURIComponent(m) + aq).then(j => {
        if (j && !j.error && j.name === m) {
          DS_DATA.sheets = DS_DATA.sheets || {};
          DS_DATA.sheets[m] = j;
        }
      })));
  } else if (act === "advfeat" && feat)
    jobs.push(gget("/api/feature/sheet?name=" +
      encodeURIComponent(feat) + aq).then(j => {
        if (j && !j.error && j.name === feat) DS_DATA.sheet = j;
      }));
  if (!DS_DATA.layout) jobs.push(gget("/api/ff/layout" + q).then(j => {
    if (j && !j.error && j.burn_zone) { DS_DATA.layout = j; G.layout = j; }
  }));
  if (!DS_DATA.inv) jobs.push(gget("/api/inventory").then(j => {
    if (j && !j.error && Array.isArray(j.features)) DS_DATA.inv = j;
  }));
  if (act === "advrebrand") jobs.push(gget("/api/rebrand/plan?sku=80" +
    (bdf ? "&bdf=" + encodeURIComponent(bdf) : "")).then(j => {
      if (j && !j.error) DS_DATA.rebrand = j;
    }));
  if (act === "advhunt") jobs.push(gget("/api/glitch/status").then(j => {
    if (j && !j.error) DS_DATA.glitch = j;
  }));
  (async () => {
    await Promise.all(jobs);
    if (DS_DATA.act === act &&
        document.getElementById("dsheet").classList.contains("open"))
      renderDSheet(act, feat || "");
  })();
}
function openDSheet(act, feat) {
  const v = DSHEET_VIEW[act];
  if (!v) return;
  DSHEET_LAST = { act: act, feat: feat || "",
                  focusEl: document.activeElement, y: window.scrollY };
  document.getElementById("dsheet-title").textContent = v.title;
  const bg = document.getElementById("dsheet");
  bg.classList.add("open");
  bg.scrollTop = 0;
  renderDSheet(act, feat || "");
  dsFetch(act, feat || "");
  // task 98 (rev-87 P1/P2): focus lands on CLOSE — never on the
  // footer's 'Open Advanced mode', whose Enter reflex threw readers into
  // Advanced before they read a word. scrollTop is pinned to 0 AFTER the
  // focus so the scroll-into-view cannot strand the intro + glossary
  // off-screen (that focus was what opened every sheet at its bottom).
  const c = document.getElementById("dsheet-close");
  if (c) c.focus();
  bg.scrollTop = 0;
}
function closeDSheet() {
  const bg = document.getElementById("dsheet");
  if (!bg.classList.contains("open")) return;
  bg.classList.remove("open");
  // restore where the reader was (scroll + focus). Task 48's repaint
  // signature machinery has NOT landed on this HEAD, so this is the
  // sheet's own restore, ordered as 48's groundwork will expect.
  const last = DSHEET_LAST; DSHEET_LAST = null;
  if (last) {
    window.scrollTo(0, last.y);
    if (last.focusEl && last.focusEl.isConnected &&
        typeof last.focusEl.focus === "function") last.focusEl.focus();
  }
}
// The deep-links the four guide actions performed BEFORE task 50, verbatim:
// once the user opts in via the sheet footer, behavior is identical to
// today's escape (these are the ONLY setMode("advanced") call sites besides
// #modeseg-advanced and the first-visit chooser).
function guideDeepLink(act, feat) {
  if (act === "rawdump") {
    setMode("advanced"); switchTab("explorer");   // pure UI navigation
  } else if (act === "advhunt") {
    setMode("advanced"); switchTab("glitch");     // pure UI navigation
  } else if (act === "advfeat") {
    // §4 deep-link: Advanced Explorer with the feature focus carried in
    // the URL (the P4 Explorer highlight reads #feature=<name>)
    setMode("advanced"); switchTab("explorer");
    try { history.replaceState(null, "", "#feature=" + encodeURIComponent(feat || "")); }
    catch (e) { location.hash = "feature=" + encodeURIComponent(feat || ""); }
    guideFeatFocus(feat);
  } else if (act === "advrebrand") {
    setMode("advanced"); switchTab("glitch");     // pure UI navigation
    setTimeout(() => {
      const e = document.getElementById("plan-devid");
      if (e) e.scrollIntoView({block: "center"});
    }, 120);
  }
}
document.getElementById("dsheet").addEventListener("click", e => {
  if (e.target.id === "dsheet" || e.target.id === "dsheet-close") closeDSheet();
  // task 163: the minimal sheet's report line rides the EXISTING
  // fullreport download — the sheet lives outside #tab-guide, so the
  // guide delegate never sees the click; one explicit hand-off, the
  // same single implementation (built-then-200 zip, selection-scoped).
  if (e.target.closest && e.target.closest("#ds-report")) {
    e.preventDefault();
    guideAct("fullreport");
  }
});
document.getElementById("dsheet-open").addEventListener("click", () => {
  const last = DSHEET_LAST || {};
  closeDSheet();                       // clean close first (restores reader)
  guideDeepLink(last.act, last.feat);  // the user's own hand flips the mode
});
document.addEventListener("keydown", e => {
  if (e.key === "Escape" &&
      document.getElementById("dsheet").classList.contains("open"))
    closeDSheet();
});
// task 98 (rev-87 P3): the sheet is aria-modal, so Tab must not walk
// the top bar. Standard focus-trap on document (a listener on the sheet
// itself would miss the very escape it must prevent — focus outside the
// dialog fires keydown OUTSIDE it): forward Tab at the last focusable
// element wraps to the first, Shift+Tab at the first wraps to the last,
// and a stray focus anywhere outside the open sheet is pulled back to the
// nearest edge on the next Tab. Esc behaviour above is unchanged.
document.addEventListener("keydown", e => {
  if (e.key !== "Tab") return;
  const bg = document.getElementById("dsheet");
  if (!bg.classList.contains("open")) return;
  const fs = [...bg.querySelectorAll(
    'button, a[href], input, select, textarea, [tabindex]:not([tabindex="-1"])')]
    .filter(el => !el.disabled && el.offsetParent !== null);
  if (!fs.length) { e.preventDefault(); return; }
  const first = fs[0], last = fs[fs.length - 1];
  const cur = document.activeElement;
  const inside = bg.contains(cur);
  if (e.shiftKey) {
    if (!inside || cur === first) { e.preventDefault(); last.focus(); }
  } else if (!inside || cur === last) {
    e.preventDefault(); first.focus();
  }
});

// ---- the mode-sync hook (P1's applyMode calls this) + live derivation ----
window.__guideSync = (simple) => {
  mountStrip(simple);
  if (GDUMP) GDUMP.textContent = simple ? "⟳ Scan my card" : "⟳ Run full dump";
  if (!simple) g1restore();
  G.sig = "";
  try { renderGuide(); } catch (e) {}
  if (simple) guideTick();
};
async function guideTick() {
  if (!document.body.classList.contains("mode-simple")) return;
  // P4 step-6 sources ride the SAME 3 s poll: journal verdicts + cold-cycle
  // outcome are fresh server reads every tick (never stored state)
  // task-129d: TWO journal channels — the bench-wide one (G.hist) keeps
  // the labelled 'across bench records' receipts honest, the selection-
  // bound one (histSelQs → ?chip= / ?bdf=) feeds G.histMine: the OWN
  // receipts (guide step 6) rendered straight from the chip-scoped
  // source. legacy_events (129's other-cards channel) are NEVER folded
  // into either — they stay a labelled, separate view.
  const selQ = (typeof histSelQs === "function")
    ? histSelQs() : {qs: "", exact: false};
  const [dj, gj, pj, hj, sj, rj] = await Promise.all([gget("/api/driver"),
    gget("/api/glitch/status"), gget("/api/gpus"),
    gget("/api/burn/history"),
    selQ.qs ? gget("/api/burn/history" + selQ.qs) : Promise.resolve(null),
    gget("/api/system/reboot/status")]);
  if (dj && !dj.error) G.driver = dj;
  if (pj && Array.isArray(pj.gpus)) G.gpus = pj.gpus;
  if (hj && Array.isArray(hj.events)) G.hist = hj.events;
  G.histMine = (sj && Array.isArray(sj.events)) ? sj.events : null;
  // 141 HIT-1: record the CHANNEL this answer arrived on — true only
  // when the request rode the server-exact ?chip= channel; a ?bdf=
  // (slot) answer must never be folded wholesale downstream.
  G.histMineExact = !!(selQ.exact && Array.isArray(sj && sj.events));
  // task 52: post-first-burn availability — the guide-header full-report
  // button appears the moment the burn journal has >=1 entry
  const frrow = document.getElementById("g-frrow");
  if (frrow) {
    const want = (Array.isArray(G.hist) && G.hist.length) ? "" : "none";
    if (frrow.style.display !== want) frrow.style.display = want;
  }
  if (rj && !rj.error) G.reboot = rj;
  if (!flashTimer) gget("/api/flash/status").then(j => {
    if (!j || !j.card) return;
    const was = JSON.stringify(swCard()); flashSeen(j);
    if (JSON.stringify(swCard()) !== was) { G.sig = ""; renderGuide(); }
  });
  winPoll();
  if (gj && !gj.error) G.campaign = gj;
  const shotN = ((G.campaign || {}).stats || {}).attempts || 0;
  if (!(G.campaign || {}).running) G.tally = null;
  else if (!G.tally || G.tally.n !== shotN) G.tally = {n: shotN, t: Date.now()};
  try { renderGuide(); } catch (e) {}
}
setInterval(guideTick, 3000);
// the hunt panel repaints on every shot: remember whether its details are open
document.addEventListener("toggle", e => {
  if (e.target.id === "hunt-more" && e.target.isConnected) G.huntMore = e.target.open;
}, true);
// ---- the typed-BURN gate wiring (overlay defined beside the dialogs) ----
document.getElementById("bg-fire").onclick = () => { burnGateFire(); };
document.getElementById("bg-cancel").onclick = () => {
  // 227R2 C1: cancel records the SAME verdict the old native-deny left —
  // "Cancelled — nothing was armed." must be a FACT the face shows, not a
  // silence the user interprets.
  G.armRes = {cancelled: true};
  closeBurnGate(); G.sig = ""; renderGuide(); };
document.getElementById("bg-phrase").addEventListener("keydown", e => {
  if (e.key === "Enter") burnGateFire();
});
// task 51: the scarce ack gates the typed input, nothing else (comfortable
// and careful tiers never see this row — the p42/p43 flow is unchanged).
// task 114b F5: the disputed ack shares the lock — each listener
// re-derives the COMBINED state, never its own boolean alone.
document.getElementById("bg-ack").addEventListener("change", e => {
  const i = document.getElementById("bg-phrase");
  i.disabled = burnGateLocked();
  if (e.target.checked && !i.disabled) { try { i.focus(); } catch (er) {} }
});
document.getElementById("bg-ackd").addEventListener("change", e => {
  const i = document.getElementById("bg-phrase");
  i.disabled = burnGateLocked();
  if (e.target.checked && !i.disabled) { try { i.focus(); } catch (er) {} }
});
document.getElementById("burngate").addEventListener("click", e => {
  if (e.target.id === "burngate") { G.armRes = {cancelled: true}; closeBurnGate(); G.sig = ""; renderGuide(); }
});
document.addEventListener("keydown", e => {
  if (e.key === "Escape" &&
      document.getElementById("burngate").classList.contains("open")) {
    // 227R2 C1: Escape is a DENIAL — record the same verdict as the button.
    G.armRes = {cancelled: true};
    closeBurnGate(); G.sig = ""; renderGuide();
  }
});
// keep a dump that just landed visible in the guide without waiting a tick
const _renderAllBase = renderAll;
renderAll = function () {
  _renderAllBase();
  if (document.body.classList.contains("mode-simple")) { try { renderGuide(); } catch (e) {} }
};
// initial home for the strip/controls (boot's applyMode re-syncs with every
// tab pane built); render once so the stepper paints before the first tick
mountStrip(document.body.classList.contains("mode-simple"));
try { renderGuide(); } catch (e) {}

// ---------------------------------------------------------------- boot
renderStateBtns();
fetchStock();
wireRowBtns();
renderAll();
const initialTab = (location.hash || "").replace("#", "");
if (["glitch", "drivers", "gpu", "oc", "bench", "stress", "hbm", "syslog"].includes(initialTab)) switchTab(initialTab);

// Frozen tab bar: publish the sticky container's height as --sticktop so the
// sticky side rails park below it instead of overlapping. Feature-checked —
// without ResizeObserver the livebar just sticks at 0 (previous behaviour).
const sticktopEl = document.querySelector(".sticktop");
if (sticktopEl && window.ResizeObserver) {
  const setSticktop = () => document.documentElement.style.setProperty(
      "--sticktop", sticktopEl.getBoundingClientRect().height + "px");
  new ResizeObserver(setSticktop).observe(sticktopEl);
  setSticktop();
}
__LIVEBOOT__
</script>
<div id="reboot-modal" style="display:none;position:fixed;inset:0;background:rgba(0,0,0,.55);z-index:99;align-items:center;justify-content:center">
  <div class="card" style="min-width:340px;max-width:440px">
    <h3>⏻ Cold reboot</h3>
    <div class="chips"><span class="pill warnl" id="rb-phase">issuing…</span><span class="pill" id="rb-elapsed">0 s</span></div>
    <div class="logbox" id="rb-log" style="margin-top:8px"></div>
    <div class="note" style="margin-top:6px">Pings the host every 2 s; this window reloads the console automatically when it is back.</div>
  </div>
</div>
<div id="activity-modal" style="display:none;position:fixed;inset:0;background:rgba(0,0,0,.55);z-index:99;align-items:center;justify-content:center">
  <div class="card act-card" role="dialog" aria-modal="true" aria-label="Session history">
    <div class="act-head"><h3>📜 Session history</h3><button class="btn" id="ab-close" type="button">Close</button></div>
    <div class="act-sub"><span class="note">Newest first. Click a line for the exact request and answer.</span>
      <label class="note"><input type="checkbox" id="ab-all"> Show background steps</label></div>
    <div id="ab-log" tabindex="0" aria-label="Actions, newest first"></div>
  </div>
</div>
</body>
</html>
"""

LIVEBAR = """
  <div class="card" id="livebar">
    <div class="flexline" style="margin:0">
      <span id="liveind" class="pill warnl" aria-live="polite">connecting…</span>
      <span class="pill">GPU:
        <select id="gpusel" title="select which GA100 the Fuse Explorer targets">
          <option value="">default</option>
        </select></span>
      <!-- task-129d: CHIP identity of the SELECTED card (130 row 1 — the
           slot alone never names the card; serial + chip key short form,
           refreshed by fetchLive from the /api/live witness) -->
      <span class="pill mono" id="chipid" title="identity of the card in the selected slot — serial + chip key (fuse-derived); receipts and the burn gate bind to THIS">chip: no witness</span>
      <span class="pill">page poll:
        <select id="pollsel">
          <option value="0" selected>off</option>
          <option value="1000">1s</option>
          <option value="2000">2s</option>
          <option value="5000">5s</option>
        </select></span>
      <button class="btn" id="fulldump">⟳ Run full dump</button>
      <span class="note">A full scan reads the card's fuses directly — don't run it while another
        glitch/burn tool is talking to the card. The big live readout refreshes only when you ask;
        the status feed, system log, burn log and GPU monitor keep updating by themselves.</span>
    </div>
    <div class="card verdict warnv" id="live-follow" style="display:none;margin-top:8px"></div>
    <div class="card verdict warnv" id="boundpanel" style="display:none;margin-top:8px"></div>
    <div class="card verdict warnv" id="boundbar" style="display:none;margin-top:8px;padding:6px 14px"></div>
    <div id="feed" class="mono" aria-live="polite"></div>
  </div>
"""

LIVEBOOT = r"""
// ---------------------------------------------------------------- live layer
(function () {
  const ind = document.getElementById("liveind");
  const el_cardless = document.getElementById("cardless");
  const feedEl = document.getElementById("feed");
  const feedLines = [];
  let prev = null, timer = null;
  // History browser state (task 23): HIST = {dir, at_present} while an
  // explicitly picked saved dump is on screen. The DEFAULT face is the
  // present card's own data only — another card's dump never renders unless
  // the user opens the picker. liveCard tracks the last /api/live verdict so
  // the empty state can name the card's serial.
  // task 224 (owner ruling): the dump browser is FULLY STATIC. Entering
  // browse mode PAUSES the periodic poll scheduler (light + heavy) — zero
  // refresh traffic while browsing, the view is a frozen file. HIST.at_present
  // is the static presence snapshot taken at entry (present/serial/chip/bdf/ts
  // of the last pre-browse /api/live verdict); the strip renders from that
  // snapshot and nothing refreshes it. Back to current resumes the scheduler
  // and forces an immediate heavy refresh before the strip clears.
  let HIST = null;
  let liveCard = null;
  let lightTimer = null, winTimer = null;
  // Scheduler-level pause (NOT per-request `if (HIST) return` guards): while
  // browsing, no interval exists at all, so no /api/live (or any data fetch)
  // can be issued — testable by counting fetches. winTimer is the burn-window
  // poll — it rides /api/live too, so it must freeze with the view (224).
  function pausePoll() {
    if (lightTimer) { clearInterval(lightTimer); lightTimer = null; }
    if (heavyTimer) { clearInterval(heavyTimer); heavyTimer = null; }
    if (winTimer) { clearInterval(winTimer); winTimer = null; }
  }
  function resumePoll() {
    if (!lightTimer)
      lightTimer = setInterval(() => { if (!document.hidden) fetchLive(false); }, 2000);
    if (!winTimer)
      winTimer = setInterval(() => { if (!document.hidden) pollWindow(); }, 2000);
    const ms = +(localStorage.getItem("ga100.pollMs") || 0);
    if (ms > 0 && !heavyTimer) heavyTimer = setInterval(() => fetchLive(true), ms);
  }
  // task 222: the simple-mode guide lives in another script scope and must
  // know when the view shows a saved dump — its /api/ff/plan scheduler
  // plans the LIVE card, which is the WRONG card while browsing. The live
  // layer is the single source: it publishes the browsing state on
  // window.__fuseBrowsing and fires "fuse:browsing" so the guide can
  // pause/resume its scheduler honestly (option 4: pause + label).
  function setHist(h) {
    if (h && !h.at_present) {
      // task 224: freeze PRESENCE at browse entry — the last pre-browse
      // /api/live verdict becomes a snapshot, never a live tail.
      h.at_present = liveCard ? { present: !!liveCard.present,
        serial: liveCard.serial || null, chip: liveCard.chip || null,
        bdf: liveCard.bdf || null, ts: liveCard.ts || null } : null;
    }
    HIST = h;
    window.__fuseBrowsing = h ? {dir: h.dir, serial: (D && D.serial) || null,
                                 started: (D && D.started) || null} : null;
    // 227b F6+F7: the single browse entry/exit point also paints the mode —
    // body.browsing drives the amber chrome (CSS), and the ONE shared
    // sticky 'Back to current' bar shows/hides here (never duplicated per
    // tab; the #dumpsrc strip keeps its text but no private button).
    document.body.classList.toggle("browsing", !!h);
    const hb = document.getElementById("histbar");
    if (hb) hb.classList.toggle("on", !!h);
    // task 231 FIX2: the loud, persistent source banner above the
    // placement-policy region (the plan face paints its own in
    // renderPlan). Honest-only: names the dump dir + the dump's OWN
    // capture ts; claims nothing about freshness the code cannot verify.
    const pdb = document.getElementById("policy-dump-banner");
    if (pdb) {
      if (h) {
        const capTs = (window.__fuseBrowsing && window.__fuseBrowsing.started) ||
                      (typeof D !== "undefined" && D && D.started) || "?";
        pdb.innerHTML = `<b class="warn">Viewing saved dump ` +
          `${esc(String(h.dir || "saved dump"))} captured ${esc(String(capTs))} ` +
          `— not your live card.</b> ` +
          `<button class="btn" id="policy-dump-back" type="button">← Back to live card</button>`;
        pdb.style.display = "";
        const pbk = document.getElementById("policy-dump-back");
        if (pbk) pbk.onclick = () => backToCurrent();
      } else {
        pdb.style.display = "none";
        pdb.innerHTML = "";
      }
    }
    if (h) {
      const hl = document.getElementById("histbar-label");
      if (hl) hl.textContent = "view frozen (" + (h.dir || "saved dump") +
        ") — live data paused; press Back to current first";
      const hbk = document.getElementById("histback");
      if (hbk) hbk.onclick = backToCurrent;
    }
    if (h) pausePoll(); else resumePoll();   // task 224: scheduler pause/resume
    try { document.dispatchEvent(new Event("fuse:browsing")); } catch (e) {}
  }
  // task 48: the per-response ts is a CLOCK, not data — remember the stamp
  // of the last real payload change and only surface THAT on idle polls.
  let LIVE_CONTENT = null, LIVE_STAMP = "";

  function note(msg, cls) { uiText(ind, msg); uiCls(ind, "pill " + (cls || "")); }
  function cardlessBanner(msg) {
    // card-less boot is a supported state: one honest banner until a card
    // appears (self-heals on the next successful poll). The saved-dump
    // panels below stay rendered — setStale("absent") labels and dims
    // them instead of blanking them (browsing saved dumps card-less is
    // a feature; masquerading as live is the defect).
    if (!el_cardless || !/no GA100/i.test(msg)) return;
    uiPaint("cardless", el_cardless,
      `<b class="bad">⚠ ${esc(msg)}</b> — no card in ` +
      `the slot. Insert a GA100 and the console self-detects it on the next ` +
      `poll; endpoints answer their honest error meanwhile and the Support ` +
      `bundle stays available.`);
    uiDisp(el_cardless, "");
  }
  function hideCardless() {
    if (el_cardless) uiDisp(el_cardless, "none");
  }
  function setStale(reason, curSerial) {
    // the panels below show a SAVED dump, not the present card's live
    // state: name the source (serial + dump ts), dim the wrapper, and
    // re-render the header meta with the SAVED DUMP OF prefix.
    if (!(D.row_count > 0)) return;   // empty seed: nothing to label
    STALE = { reason: reason, curSerial: curSerial || null };
    const strip = document.getElementById("dumpsrc");
    if (strip) {
      const tail = reason === "absent" ? "no GA100 present"
        : "different card present (serial " + esc(curSerial || "unknown") + ")";
      uiPaint("dumpsrc", strip, `<b class="warn">showing saved dump of card serial ` +
        `${esc(D.serial || "unknown")} (dumped ${esc(D.started || "?")})</b> — ${tail}`);
      uiDisp(strip, "");
    }
    const w = document.getElementById("dumpwrap");
    if (w) w.classList.add("stale");
    renderMeta();
  }
  function clearStale() {
    if (!STALE) return;
    STALE = null;
    const strip = document.getElementById("dumpsrc");
    if (strip) uiDisp(strip, "none");
    const w = document.getElementById("dumpwrap");
    if (w) w.classList.remove("stale");
    renderMeta();
  }
  // ---- empty state + saved-dumps history browser ----
  function updateEmptyState() {
    // no dump data on screen and not browsing history -> clean empty face:
    // hide the dump-derived panels, show the reason + a browse affordance.
    const el = document.getElementById("nodata");
    if (!el) return;
    const empty = !(D.row_count > 0) && !HIST;
    uiDisp(el, empty ? "" : "none");
    const w = document.getElementById("dumpwrap");
    if (w) uiDisp(w, empty ? "none" : "");
    if (!empty) return;
    const who = liveCard && liveCard.present
      ? `No dump yet for this card (serial ${esc(liveCard.serial || "unknown")}).`
      : "No GA100 present — nothing live to show.";
    uiPaint("nodata", el, `<b class="warn">${who}</b> ` +
      `<button class="btn" id="nodata-browse">Browse saved dumps</button>`);
    document.getElementById("nodata-browse").onclick = openPicker;
  }
  function closePicker() {
    document.getElementById("dpbg").classList.remove("open");
  }
  async function openPickerList() {
    const list = document.getElementById("dumplist");
    list.innerHTML = '<span class="note">loading saved dumps…</span>';
    let arr;
    try { arr = await jget("/api/dumps" + bdfQs()); }
    catch (e) { list.innerHTML = '<span class="bad">⚠ ' + esc(String(e)) + "</span>"; return; }
    if (!arr.length) { list.innerHTML = '<span class="note">no saved dumps yet.</span>'; return; }
    // task-129d owner-scope rule (130 rows 3+4, doctrine items 1+2): this
    // card's own dumps ride the main list; anything FOREIGN (chip witness
    // differs — incl. a serial re-label whose chip disagrees), every
    // slot-bucket (bdf-<bdf>) dump that did not yield the live chip key,
    // and every unverifiable entry land in ONE explicitly-labelled
    // 'other cards in this slot' collapsed group — listed, never merged,
    // never shown as this card's history.
    const isOther = e => e.unreadable || e.foreign ||
      ((e.bucket === "slot" || e.bucket === "legacy") && !e.current);
    const chipTag = e => e.chip
      ? ` · <span class="mono">chip ${esc(String(e.chip).slice(0, 12))}…</span>`
      : ` · <span class="note">no chip key</span>`;
    const row = e => {
      if (e.unreadable) return `<div class="dumptrow unreadable mono">${esc(e.dir)} — ` +
        `unreadable (${esc(String(e.unreadable))})</div>`;
      // 227b F8+P5: the cold-boot re-dump advice rides a row ONCE, with the
      // explicit wait copy (225-P5: 'power off >= 60 s', not the ambiguous
      // 'Cold reboot 60 s'). A row that is BOTH read-state-mismatched and
      // unstable used to print the whole advice twice.
      const advice = "re-dump after cold boot (⏻ Cold reboot — power off >= 60 s)";
      const flags = [];
      const unstable = e.read_stable === false;
      if (e.driver_bound) flags.push("driver-bound");
      if (e.verified === false) flags.push("UNVERIFIED");
      if (e.foreign) flags.push("foreign chip");
      // task 223: same serial + different chip witness = THIS card in a
      // different fuse/read state (a disturbed capture), never "foreign".
      // An uncertified read says so and points at the console's real cold
      // cycle (⏻ Cold reboot, top bar) — the only true card cold cycle.
      // task 227d rider: the READ UNSTABLE variant ALWAYS carries the
      // explicit wait copy (p62 w3); the mismatch flag carries it only when
      // the row is not also unstable — one merged copy per row, never twice.
      else if (e.read_state_mismatch) flags.push("same card — different fuse/read state" +
        (unstable ? "" : " — " + advice));
      if (unstable) flags.push("READ UNSTABLE — " + advice);
      // 227b P2: minute precision on screen, the FULL timestamp stays in
      // the title attribute (provenance is never lost, just not shouted).
      const ts = String(e.dumped || "?");
      const tm = ts.match(/^(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2})/);
      const tsShown = tm ? tm[1] + " " + tm[2] : ts;
      // 227b P3: no per-row '(current card)' tag spam — one group header
      // (see dumphdr-cur below) names the whole block instead.
      return `<div class="dumptrow" data-dir="${esc(e.dir)}">` +
        `<b class="mono">${esc(e.serial || "no serial")}</b>` + chipTag(e) + ` · ` +
        `<span class="mono" title="${esc(ts)}">${esc(tsShown)}</span>` +
        (flags.length ? ` · <span class="warn">${flags.join(" · ")}</span>` : "") +
        ` · ${e.row_count} rows` +
        `</div>`;
    };
    const mine = arr.filter(e => !isOther(e)).map(row).join("");
    const curN = arr.filter(e => !isOther(e) && e.current && !e.unreadable).length;
    const others = arr.filter(isOther);
    list.innerHTML = (curN ? `<div class="note" id="dumphdr-cur" ` +
      `style="padding:6px 12px 2px"><b>(current card)</b> — this card's own ` +
      `saved dumps, newest first</div>` : "") + mine + (others.length
      ? `<details id="dplist-other" class="note" style="margin-top:6px">` +
        `<summary><b>Other cards in this slot</b> (${others.length}) — ` +
        `dumps that are NOT this card's history (different chip key, filed ` +
        `by slot so their card cannot be verified, or unreadable)</summary>` +
        others.map(row).join("") + `</details>`
      : "");
    list.querySelectorAll(".dumptrow[data-dir]").forEach(el =>
      el.onclick = () => pickDump(el.dataset.dir));
  }
  async function openPicker() {
    // modal popup (like the unit audit): reachable from every tab, the
    // backdrop click and Escape close it — no longer an inline card that
    // only exists inside the Fuse Explorer pane
    const bg = document.getElementById("dpbg");
    bg.classList.add("open");
    bg.scrollTop = 0;
    await openPickerList();
  }
  function applyDumpData(j) {
    const hex = j.hexnonzero; delete j.hexnonzero;
    Object.assign(D, j); D.hexnonzero = hex || [];
    renderAll(); renderPlan(); renderQueue();
    loadMasterPlan();    // task 221b: dump change re-fetches the server plan
    refreshBurnFormDefaults();   // burn-form targets follow the newly loaded dump
    fetchStock();                // stock baseline follows the displayed card
  }
  async function pickDump(dir) {
    try {
      const j = await jget("/api/dumps/get?dir=" + encodeURIComponent(dir));
      if (j.error) { note("⚠ " + j.error, "badl"); return; }
      // task 224: setHist FIRST — it snapshots the presence, PAUSES the poll
      // scheduler and marks the browsing state before the dump paints.
      setHist({ dir: dir, serial: j.serial || null, started: j.started || null });
      applyDumpData(j);
      showHistStrip(j);
      closePicker();
      note("browsing saved dump — " + dir + " — view frozen, poller paused", "warnl");
    } catch (e) { note("⚠ saved dump failed (" + e + ")", "badl"); }
  }
  function histSnap() {
    // task 224 (owner ruling): presence honesty is a STATIC snapshot taken
    // at browse entry — "card <serial> in socket as of <ts>". The frozen
    // view never refreshes, so nothing here tracks the live present; the
    // strip is honesty chrome over a frozen file, nothing more.
    const ap = HIST && HIST.at_present;
    if (!ap) return ` — <span class="note">presence unknown when browsing began</span>`;
    if (!ap.present) return ` — <b class="bad">no GA100 in socket as of ` +
      `${esc(ap.ts || "?")}</b>`;
    return ` — <b>card ${esc(ap.serial || "unknown")} in socket as of ` +
      `${esc(ap.ts || "?")}</b>`;
  }
  function showHistStrip(j) {
    // task 22's stale chrome, repurposed for explicit history: dim +
    // label the panels, name the exact dump, offer the way back.
    // task 224: the presence tail is the STATIC entry snapshot (histSnap) —
    // re-rendering this is idempotent; nothing in browse mode refreshes.
    const s = j || D;
    STALE = { reason: "history", curSerial: null };
    const w = document.getElementById("dumpwrap");
    uiDisp(w, "");
    w.classList.add("stale");
    const strip = document.getElementById("dumpsrc");
    // 227b F6: the strip keeps its honesty text (pinned by p61) but the
    // 'Back to current' button now lives ONCE in the sticky histbar —
    // setHist() shows it on every tab; no private duplicate here.
    // 227d F22 nit: a slot-bucket dump (serial unknown) must name the
    // bdf-<slot> dir it was filed under — appended AFTER the pinned
    // fragments, which stay byte-identical.
    const dirShown = (HIST && HIST.dir) || (s && s.dir) || "";
    const dirTail = (!s.serial && dirShown)
      ? ` — <span class="note">filed under ${esc(dirShown)}</span>` : "";
    uiPaint("dumpsrc", strip, `<b class="warn">Browsing saved dump — serial ` +
      `${esc(s.serial || "unknown")}, dumped ${esc(s.started || "?")}</b>` +
      histSnap() + ` — browsing saved dump; view frozen` + dirTail);
    uiDisp(strip, "");
    renderMeta();
    updateEmptyState();
  }
  async function backToCurrent() {
    // leave history mode: restore the default resolution — the present
    // card's own newest saved dump read back from disk (no new sweep),
    // else the pristine seed (empty state when the card has no dump).
    // task 224 (owner ruling): leaving the frozen view RESUMES the poll
    // scheduler and forces an immediate heavy refresh (/api/live + /api/full
    // + plan) before the strip clears — the user never stares at a stale
    // frame. If the card in the socket is NOT the one that was there when
    // browsing began (serial or chip witness moved), the view is NOT
    // silently swapped: the existing different-card ritual labels it and
    // the user re-accepts the new card (⟳ Run full dump) before the burn
    // surfaces light up.
    const ap = HIST && HIST.at_present;
    HIST = null;
    STALE = null;
    setHist(null);   // task 224: resumes the poll scheduler + guide scheduler
    let lj = null;
    try {
      lj = await (await fetch("/api/live" + bdfQs(), { cache: "no-store" })).json();
    } catch (e) {}
    const pres = (lj && !lj.error && !lj.paused)
      ? { serial: lj.serial || null, chip: lj.chip || null } : null;
    if (ap && pres && ((pres.serial || null) !== (ap.serial || null) ||
                       (pres.chip || null) !== (ap.chip || null))) {
      // different card in the socket since browsing began — the existing
      // different-card ritual (setStale) labels the SHOWN saved dump; the
      // saved dump's rows are never swapped for the new card's image.
      note("⚠ different card in the socket since browsing began — the view " +
           "stays on the saved dump; read the new card (⟳ Run full dump) to " +
           "accept it", "warnl");
      setStale("different", pres.serial);
      updateEmptyState();
      fetchLive(true);    // heavy: the ritual's live status stays honest
      loadMasterPlan();   // plan follows the PRESENT card, under the loud label
      return;
    }
    try {
      const arr = await jget("/api/dumps" + bdfQs());
      const cur = (arr || []).find(e => e.current && !e.unreadable);
      if (cur) {
        const j = await jget("/api/dumps/get?dir=" + encodeURIComponent(cur.dir));
        if (j.error) throw new Error(j.error);
        applyDumpData(j);
        note("showing this card's newest saved dump — " + j.started, "okl");
      } else {
        D = JSON.parse(JSON.stringify(SEED));
        renderAll(); renderPlan(); renderQueue();
        loadMasterPlan();    // task 221b: dump change re-fetches the server plan
        refreshBurnFormDefaults();
      }
    } catch (e) { note("⚠ back-to-current failed (" + e + ")", "badl"); }
    // task 224: immediate heavy refresh — /api/live heavy NOW (not one poll
    // interval old), then /api/full; the strip clears only once the refresh
    // path has been issued.
    await fetchLive(true);
    fullDump();
    document.getElementById("dumpsrc").style.display = "none";
    document.getElementById("dumpwrap").classList.remove("stale");
    updateEmptyState();
  }
  function followNote(id, n) {
    // amber honesty banner: console follows a card other than the configured BDF
    const el = document.getElementById(id);
    if (!el) return;
    if (n) { uiText(el, "⚠ " + n); uiDisp(el, ""); }
    else uiDisp(el, "none");
  }
  function feed(line) {
    const ts = new Date().toTimeString().slice(0, 8);
    feedLines.unshift(ts + "  " + line);
    if (feedLines.length > 40) feedLines.pop();
    uiPaint("feed", feedEl, feedLines.map(esc).join("<br>"));
  }
  function flash(key) {
    const el = document.querySelector('[data-key="' + key + '"]');
    if (el) { el.classList.remove("flash"); void el.offsetWidth; el.classList.add("flash"); }
  }
  function diff(j) {
    if (!prev) { prev = j; return; }
    for (const grp of ["status", "shadow"]) {
      const a = prev[grp] || {}, b = j[grp] || {};
      for (const k of Object.keys(b)) {
        if (JSON.stringify(a[k]) !== JSON.stringify(b[k])) {
          const o = a[k], n = b[k];
          feed(`${grp}.${k}: ${typeof o === "number" ? fmt(o) : o} → ${typeof n === "number" ? fmt(n) : n}`);
          flash(grp + "." + k);
        }
      }
    }
    prev = j;
  }
  // ---- GPU selection (Fuse Explorer target) ----
  const selBdf = () => localStorage.getItem("ga100.bdf") || "";
  const bdfQs = () => { const b = selBdf(); return b ? "?bdf=" + encodeURIComponent(b) : ""; };
  async function populateGpuSel() {
    try {
      const j = await jget("/api/gpus");
      const sel = document.getElementById("gpusel");
      const gpus = j.gpus || [];
      // detected cards only — a configured-but-absent BDF is never an
      // option; the effective default carries the (default) suffix
      uiPaint("gpusel", sel, gpus.map(g => `<option value="${esc(g.bdf)}">${esc(g.bdf)}` +
        ` · ${esc(g.driver || "no driver")}` +
        (g.goldilocks ? " · GOLDILOCKS" : "") +
        (g.bdf === j.default ? " (default)" : "") +
        (g.error ? " · " + esc(g.error.slice(0, 40)) : "") + `</option>`).join(""));
      const saved = selBdf();
      const eff = (saved && gpus.some(g => g.bdf === saved))
                  ? saved : (j.default || "");
      if (sel.value !== eff) sel.value = eff;
      // a saved target that no longer exists (card moved slots, host
      // swapped) must not keep every /api/live poll on a ghost — the
      // whole console follows the detected default instead (owner:
      // "41:00.0 is not a GA100" banner while the picker showed 81:00.0)
      if (saved && eff !== saved) {
        if (eff) localStorage.setItem("ga100.bdf", eff);
        else localStorage.removeItem("ga100.bdf");
      }
      followNote("live-follow", j.default_note);
      sel.onchange = () => {
        if (sel.value) localStorage.setItem("ga100.bdf", sel.value);
        else localStorage.removeItem("ga100.bdf");
        note("GPU target switched to " + (sel.value || "default") +
             " — reloading…", "warnl");
        fetchLive(true); fullDump(); fetchStock();
      };
    } catch (e) { /* static mode or service error: keep default only */ }
  }
  // task-129d: the status rail names the CHIP, not the slot (130 row 1).
  // Serial is the secondary key; the chip key short form is the identity
  // the receipts and the burn gate bind to. No witness => says so plainly
  // (never invents one).
  // task 227d F17 (227e F17): when the PRESENT serial changes, the chip
  // witness may still be the server's TTL-cached read of the PREVIOUS card
  // (LIVE_CHIP_TTL_S). Pairing the old witness with the new serial is an
  // identity mix on the anti-spoofing key — the chip segment reads
  // "chip verifying…" (dim) from the tick the serial moves until a witness
  // computed AFTER the change lands. Server-side swap invalidation already
  // exists; the client must simply never pair old witness + new serial.
  const pillIdent = { serial: null, chip: null, verify: false, verifyT: 0 };
  function paintChipPill(serial, chip) {
    const el = document.getElementById("chipid");
    if (!el) return;
    const serialChanged = !!(serial && pillIdent.serial && serial !== pillIdent.serial);
    const chipChanged = chip !== pillIdent.chip;
    if (serialChanged && !chipChanged) { pillIdent.verify = true; pillIdent.verifyT = Date.now(); }
    else if (pillIdent.verify &&
             (chipChanged || Date.now() - pillIdent.verifyT > 30000))
      pillIdent.verify = false;   // fresh witness (or safety: never wedge)
    pillIdent.serial = serial || null; pillIdent.chip = chip || null;
    const verifying = pillIdent.verify;
    const cs = verifying ? `<span class="note">chip verifying…</span>`
             : chip ? esc(String(chip).slice(0, 12)) + "…" : "none";
    uiPaint("chipid", el,
      (verifying ? "chip verifying…" : `chip ${cs}`) +
        (serial ? ` · ${esc(String(serial))}` : " · serial not readable"));
    // p48 idle invariant: the 2 s light poll repaints this pill every
    // tick — an unguarded title write is a MutationRecord EVERY tick
    // (value-identical still counts). Guarded like every other polled
    // surface, the pill only mutates when its identity actually moves.
    uiAttr(el, "title", verifying
      ? ("chip witness re-verifying after a card change — serial " + serial +
         "; the previous card's key is never shown beside a new serial")
      : chip
      ? ("chip key " + chip + " — serial " + (serial || "not readable") +
         "; receipts and the burn gate bind to THIS chip")
      : ("no chip witness for the selected slot — serial " +
         (serial || "not readable")));
  }
  async function fetchLive(heavy) {
    try {
      const r = await fetch("/api/live" + bdfQs(), { cache: "no-store" });
      const j = await r.json();
      followNote("live-follow", j.default_note);
      if (j.paused) { note("⏸ " + j.paused, "warnl"); hideCardless();
        liveCard = { present: true, serial: j.serial || null, chip: j.chip || null,
                     bdf: j.bdf || null, ts: j.ts || null };
        paintChipPill(j.serial || null, j.chip || null);
        if (!HIST && STALE && STALE.reason === "absent") clearStale();  // card is back (serial unknown while bound: no comparison, no alarm)
        if (HIST) showHistStrip();   // task 224: re-paints the STATIC snapshot (idempotent)
        boundPanel(j); updateEmptyState(); return; }
      boundHide();
      if (j.error) { note("⚠ " + j.error, "badl"); cardlessBanner(j.error);
        if (/no GA100/i.test(j.error)) {
          liveCard = { present: false, serial: null, chip: null, bdf: j.bdf || null,
                       ts: j.ts || null };
          paintChipPill(null, null);
          if (!HIST) setStale("absent", null);   // history strip already labels the view
          else showHistStrip();   // task 224: static snapshot re-paint (idempotent)
        }
        updateEmptyState(); return; }
      hideCardless();
      // /api/live carries the PRESENT card's serial (task 20): compare it
      // with the displayed dump's serial — a mismatch must never render
      // the saved dump as present-tense live data. While browsing history
      // the strip already names the source; only the live bits refresh.
      const curSerial = j.serial || null;
      liveCard = { present: true, serial: curSerial, chip: j.chip || null,
                   bdf: j.bdf || null, ts: j.ts || null };
      // task 222 (owner bug): while browsing a saved dump NO present-card
      // data may enter D — status/shadow/tpc/readouts/never_write/driver/
      // bdf/chip stay the SAVED dump's (the old unconditional writes
      // re-painted the live card over the saved view seconds after
      // pickDump). task 224: the periodic poller never even runs while
      // browsing — this branch only fires on explicit user actions (bound
      // expand, guide rescan); the strip re-renders its STATIC snapshot.
      if (!HIST) {
        D.status = j.status; D.shadow = j.shadow;
        // task 51: Allspark readouts + never-write list ride the live payload
        // (service.enrich_readouts) — refresh the provenance-tagged tiles.
        D.readouts = j.readouts; D.never_write = j.never_write || D.never_write;
        renderNeverWrite(); renderAllsparkTiles();
        if (j.tpc !== undefined) D.tpc = j.tpc;
        if (j.driver !== undefined) D.driver = j.driver;
        if (j.bdf !== undefined) D.bdf = j.bdf;
        // task-128 W3: the chip-ID key rides /api/live once the console
        // can read it — dsHistOwn uses it to attribute serial-less
        // legacy events to the right chip.
        if (j.chip !== undefined) D.chip = j.chip;
        // task-129d: rail identity of the SELECTED card — serial + chip key
        paintChipPill(curSerial, D.chip || null);
        const staleNow = !!(curSerial && D.serial && curSerial !== D.serial);
        if (staleNow) setStale("different", curSerial); else clearStale();
      } else {
        // the pill names the PRESENT card (j.chip — never the saved
        // dump's chip); the strip re-paints its STATIC entry snapshot.
        paintChipPill(curSerial, j.chip || null);
        showHistStrip();
      }
      // task 48: only surface the ts when the rendered payload ACTUALLY
      // changed — an idle console re-runs the tick with zero paints (the
      // per-second stamp was the visible half of the repaint plague).
      const ck = JSON.stringify([j.status, j.shadow, j.readouts, j.never_write,
                                 j.tpc, j.driver, j.bdf]);
      if (ck !== LIVE_CONTENT) {
        LIVE_CONTENT = ck; LIVE_STAMP = j.ts;
        // keep the SAVED dump's ts visible while labelled
        if (!HIST && !STALE) D.started = j.ts;
      }
      diff(j);
      renderLive();  // cheap cards refresh on the light poll too; rows/hex stay heavy-only
      renderPlan(); renderQueue();
      updateEmptyState();
      note("● live — " + LIVE_STAMP, "okl");
    } catch (e) { note("⚠ service unreachable (" + e + ")", "badl"); }
  }
  // ---- task 51: Allspark-sourced surfaces (provenance tag on every tile) ----
  function renderAllsparkTiles() {
    const el = document.getElementById("t51-gpu-readouts-body");
    if (!el) return;
    const r = D.readouts;
    if (!r || (!r.GFW_BOOT && !r.FEAT_READOUT_1)) {
      uiPaint("t51-readouts", el, "Shown only while the NVIDIA driver is unloaded."); return;
    }
    const tile = (name, item, color) =>
      `<div class="card stat" style="border-color:${color}">` +
      `<div class="k">${name}</div>` +
      `<div class="v mono" style="color:${color}">` +
      `0x${(item.value >>> 0).toString(16).toUpperCase().padStart(8, "0")}</div>` +
      `<div class="note">${esc(item.note || "")}</div>` +
      `<span class="pill warnl">The Lab · unverified here</span></div>`;
    const g = r.GFW_BOOT, f = r.FEAT_READOUT_1;
    const gcol = g && g.value === 0x3FF ? "var(--ok)"
               : g && g.value === 0x1 ? "var(--warn)" : "var(--fg-subtle)";
    const fcol = f && f.value === 0 ? "var(--ok)"
               : f && f.value === 0x016DB6ED ? "var(--bad)" : "var(--fg-subtle)";
    uiPaint("t51-readouts", el, `<div class="flexline" style="gap:10px">` +
      (g ? tile("GFW_BOOT", g, gcol) : "") +
      (f ? tile("FEAT_READOUT_1", f, fcol) : "") + `</div>` +
      (g && g.value === 0x1
        ? `<div class="note" style="margin-top:6px">0x1 is the FWSEC ` +
          `failed-secure-boot-step marker — <b>not proof of a brick</b>; ` +
          `diagnose via FB trained + BAR0 responsive first.</div>` : ""));
  }
  function renderNeverWrite() {
    const el = document.getElementById("t51-neverwrite-body");
    if (!el) return;
    const list = D.never_write;
    if (!list || !list.length) {
      uiPaint("t51-neverwrite", el, "Loading…"); return;
    }
    uiPaint("t51-neverwrite", el, `<div class="gtwrap" style="margin-top:10px"><table class="gtab still">` +
      `<thead><tr><th>Register or area</th><th>Address</th><th>Value</th><th>What happens</th><th>Protection</th></tr></thead><tbody>` +
      list.map(e => `<tr><td><b class="mono">${esc(e.register)}</b></td><td class="mono">${esc(e.offset)}</td>` +
        `<td class="mono">${esc(e.value)}</td><td class="wide">${esc(e.effect)}</td>` +
        `<td>${e.enforced ? `<span class="slv g">Blocked by the console</span>` : `<span class="slv w">Not blocked</span>`}</td></tr>`).join("") +
      `</tbody></table></div>`);
  }
  async function fullDump() {
    const b = document.getElementById("fulldump");
    b.disabled = true; note("running full dump… (rows 0–511 + hex window)", "warnl");
    try {
      const r = await fetch("/api/full" + bdfQs(), { cache: "no-store" });
      const j = await r.json();
      if (j.error) { note("⚠ " + j.error, "badl"); return; }
      const hex = j.hexnonzero; delete j.hexnonzero;
      Object.assign(D, j); D.hexnonzero = hex || [];
      if (HIST) { setHist(null); clearStale(); }  // a fresh dump of the present card replaces any browsed one
      renderAll();
      renderPlan(); renderQueue();
      loadMasterPlan();    // task 221b: dump change re-fetches the server plan
      refreshBurnFormDefaults();
      fetchStock();   // this dump may have just seeded the stock baseline
      note("full dump loaded — " + j.started, "okl");
    } catch (e) { note("⚠ full dump failed (" + e + ")", "badl"); }
    finally { b.disabled = false; updateEmptyState(); }
  }
  document.getElementById("fulldump").onclick = fullDump;
  document.getElementById("dumpsbtn").onclick = e => { e.preventDefault(); openPicker(); };
  document.getElementById("dumppicker-close").onclick = closePicker;
  document.getElementById("dpbg").addEventListener("click", e => {
    if (e.target.id === "dpbg") closePicker();
  });
  document.addEventListener("keydown", e => {
    if (e.key === "Escape" &&
        document.getElementById("dpbg").classList.contains("open"))
      closePicker();
  });
  // ---- saved-dump dedupe: identical fuse content -> keep oldest, delete rest
  const kb = n => n >= 1048576 ? (n / 1048576).toFixed(1) + " MB"
              : n >= 1024 ? (n / 1024).toFixed(0) + " KB" : n + " B";
  function renderDedupe(j, applied) {
    const box = document.getElementById("dedupebox");
    if (!j.groups || !j.groups.length) {
      box.style.display = "";
      box.innerHTML = `<b class="ok">No identical dumps.</b> ` +
        `<span class="note">${j.skipped_uncomparable} dump(s) without a ` +
        `rows dict were left alone (content unprovable).</span>`;
      return;
    }
    const rows = j.groups.map(g =>
      `<div style="margin-top:6px"><span class="mono">${esc(g.serial || "no serial")}</span>` +
      ` · ${g.row_count} rows · keep <span class="mono">${esc(g.kept)}</span>` +
      ` <span class="note">(${esc(g.kept_dumped || "?")})</span><br>` +
      g.duplicates.map(d => `<span class="bad">delete</span> ` +
        `<span class="mono">${esc(d.dir)}</span> <span class="note">` +
        `(${esc(d.dumped || "?")}, ${kb(d.bytes)}` +
        (d.driver_bound ? ", driver-bound" : "") + `)</span>`).join("<br>") +
      `</div>`).join("");
    box.style.display = "";
    box.innerHTML = (applied
        ? `<b class="ok">Deleted ${j.removed.length} duplicate dump(s)</b>` +
          ` — ${kb(j.freed_bytes)} freed.`
        : `<b>${j.identical_groups} identical group(s)</b> — ` +
          `${j.duplicates} duplicate dump(s), ${kb(j.freed_bytes)} to free. ` +
          `Oldest kept per group; different content is never touched.<br>` +
          rows +
          `<div style="margin-top:8px"><button class="btn badl" id="dedupe-apply">` +
          `Delete ${j.duplicates} duplicate(s)</button></div>`) +
      (j.skipped_uncomparable ? `<br><span class="note">${j.skipped_uncomparable} ` +
        `dump(s) without a rows dict left alone.</span>` : "");
    const ab = document.getElementById("dedupe-apply");
    if (ab) ab.onclick = async () => {
      ab.disabled = true; ab.textContent = "deleting…";
      try {
        const r = await jpost("/api/dumps/dedupe", {apply: true});
        renderDedupe(r, true);
        openPickerList();          // refresh the list under the panel
      } catch (e) {
        ab.disabled = false; ab.textContent = "delete failed — retry";
      }
    };
  }
  document.getElementById("dumppicker-dedupe").onclick = async () => {
    const box = document.getElementById("dedupebox");
    box.style.display = "";
    box.innerHTML = '<span class="note">comparing fuse content…</span>';
    try { renderDedupe(await jpost("/api/dumps/dedupe", {}), false); }
    catch (e) { box.innerHTML = '<span class="bad">⚠ ' + esc(String(e)) + "</span>"; }
  };

  // ---- driver-bound guarded capture (paused live view is not a dead end) ----
  const BOUND_ACTIONS = "Issues 512 fuse CMD_READs x2 passes; writes ONLY " +
    "CTRL/ADDR/EN (never PLM, SWIFF, GPIO, voltage); restores controller " +
    "state; takes seconds; small residual risk while the driver is loaded — " +
    "do not run while a glitch tool is driving the card.";
  function fmtAge(s) {
    if (s < 90) return Math.round(s) + "s";
    if (s < 5400) return Math.round(s / 60) + " min";
    if (s < 172800) return (s / 3600).toFixed(1) + " h";
    return (s / 86400).toFixed(1) + " days";
  }
  function boundHide() {
    const el = document.getElementById("boundpanel");
    if (el) { uiDisp(el, "none"); uiAttr(el, "data-bound", "0"); }
    const bar = document.getElementById("boundbar");
    if (bar) uiDisp(bar, "none");
  }
  function boundBar(j) {
    // collapsed view: one line saying capture is still available, with the age
    const el = document.getElementById("boundpanel");
    if (el) { el.style.display = "none"; el.dataset.bound = "0"; }
    const bar = document.getElementById("boundbar");
    if (!bar) return;
    const age = j.last_dump_note || ((j.last_dump_age_s === null || j.last_dump_age_s === undefined)
      ? "no complete dump saved yet for this card"
      : "last dump for this card " + fmtAge(j.last_dump_age_s) + " ago");
    bar.innerHTML = `<span class="pill warnl">Fuse capture available (driver bound)</span> ` +
      `<span class="note">${esc(age)}.</span> ` +
      `<button class="btn" id="boundexpand">Expand ▾</button>`;
    bar.style.display = "";
    document.getElementById("boundexpand").onclick = () => {
      localStorage.removeItem("ga100.boundCollapsed");
      bar.style.display = "none";
      fetchLive(false);   // dataset.bound is "0" — next poll rebuilds the panel now
    };
  }
  function boundPanel(j) {
    const el = document.getElementById("boundpanel");
    if (!el) return;
    if (!j.manual_dump_available) { boundHide(); return; }
    if (localStorage.getItem("ga100.boundCollapsed") === "1") { boundBar(j); return; }
    const bar = document.getElementById("boundbar");
    if (bar) bar.style.display = "none";
    if (el.dataset.bound === "1") return;   // keep an open panel across polls
    el.dataset.bound = "1";
    const age = j.last_dump_note || ((j.last_dump_age_s === null || j.last_dump_age_s === undefined)
      ? "no complete dump saved yet for this card"
      : "last complete dump for this card " + fmtAge(j.last_dump_age_s) + " ago");
    el.innerHTML = `<div style="display:flex;justify-content:space-between;gap:8px;align-items:baseline">` +
      `<b>${esc(j.paused || "")}</b>` +
      `<button class="btn" id="boundcollapse">Collapse ▴</button></div>` +
      `<div class="note" style="margin-top:4px">${esc(j.paused_hint || "")}</div>` +
      `<div class="note">${esc(age)}.</div>` +
      `<div style="margin-top:6px"><button class="btn" id="boundcap">` +
      `Capture fuse dump (driver bound)</button></div>` +
      `<div id="boundconsent" style="display:none;margin-top:8px"></div>` +
      `<div id="boundresult" style="display:none;margin-top:8px"></div>`;
    el.style.display = "";
    document.getElementById("boundcap").onclick = boundConsent;
    document.getElementById("boundcollapse").onclick = () => {
      localStorage.setItem("ga100.boundCollapsed", "1");
      boundHide();
      boundBar(j);   // show the slim bar immediately, not only on the next poll
    };
  }
  function condLines(conds, onlyFailed) {
    return (conds || []).filter(c => !onlyFailed || !c.ok).map(c =>
      `<div>${c.ok ? "✅" : "❌"} <b>${esc(c.name)}</b> — read ${esc(String(c.value))}, ` +
      `expected ${esc(String(c.expected))}` +
      (c.ok || !c.hint ? "" : ` <span class="note">→ ${esc(c.hint)}</span>`) +
      `</div>`).join("");
  }
  async function boundConsent() {
    const c = document.getElementById("boundconsent");
    c.style.display = ""; c.innerHTML = "checking conditions (read-only)…";
    let j;
    try { j = await (await fetch("/api/bound_dump/preflight", { cache: "no-store" })).json(); }
    catch (e) { c.innerHTML = "⚠ preflight unreachable: " + esc(String(e)); return; }
    if (j.error) { c.innerHTML = "⚠ " + esc(j.error); return; }
    c.innerHTML = `<div class="note">Conditions this capture checks` +
      (j.mock ? " <b>(mock)</b>" : "") + `:</div>` + condLines(j.conditions, false) +
      `<div class="note" style="margin-top:6px">What it does:</div>` +
      `<div class="note">${esc(BOUND_ACTIONS)}</div>` +
      `<div style="margin-top:6px"><button class="btn" id="boundgo"` +
      (j.all_ok ? "" : " disabled") + `>Capture now</button>` +
      (j.all_ok ? "" : ` <span class="note">fix the failed conditions first</span>`) +
      ` <button class="btn" id="boundcancel">Cancel</button></div>`;
    document.getElementById("boundcancel").onclick =
      () => { c.style.display = "none"; };   // back out; outer panel untouched
    if (j.all_ok) document.getElementById("boundgo").onclick = boundRun;
  }
  async function boundRun() {
    const b = document.getElementById("boundgo");
    const r = document.getElementById("boundresult");
    b.disabled = true;
    r.style.display = ""; r.innerHTML = "capturing… (512 rows ×2 passes, takes seconds)";
    try {
      const res = await fetch("/api/bound_dump", { method: "POST" });
      const j = await res.json();
      if (j.error) {
        r.innerHTML = `<span class="pill badl"><b>FAILED</b></span> ` + esc(j.error) +
          (j.conditions ? `<div style="margin-top:4px">${condLines(j.conditions, true)}</div>` : "");
        return;
      }
      const tot = (j.totals || {});
      const gpcs = ((j.tpc || {}).gpcs || []).map(g => g.available
        ? `gpc${g.gpc}: sm_now=${g.sm_now} ceiling=${g.sm_max} ` +
          `tpc_defective=${g.tpc_defective} tpc_recoverable=${g.tpc_recoverable}`
        : `gpc${g.gpc}: no data`).join("<br>");
      r.innerHTML = `<span class="pill badl"><b>UNVERIFIED (driver bound)</b></span> ` +
        `<span class="pill">SM now: <b>${tot.sm_now}</b></span>` +
        `<span class="pill okl">fuse ceiling: <b>${tot.sm_max}</b> SM</span>` +
        `<div class="mono" style="margin-top:6px">${gpcs}</div>` +
        `<div class="note">saved ${esc(j.saved || "")} · card ` +
        (j.serial ? "SN " + esc(j.serial) : "serial unreadable") +
        ` · double-pass agree: ` +
        (j.passes_agree ? "yes" : "NO") + `</div>`;
    } catch (e) { r.innerHTML = "⚠ capture failed: " + esc(String(e)); }
    finally { b.disabled = false; }
  }
  let heavyTimer = null;
  document.getElementById("pollsel").onchange = e => {
    if (heavyTimer) { clearInterval(heavyTimer); heavyTimer = null; }
    const ms = +e.target.value;
    localStorage.setItem("ga100.pollMs", String(ms));
    // task 224: while browsing the scheduler stays PAUSED — the new interval
    // only starts when Back to current resumes (resumePoll reads this ms).
    if (HIST) { note("poller stays paused while browsing a saved dump — " +
                     "it resumes on Back to current", "warnl"); return; }
    if (ms > 0) { fetchLive(true); heavyTimer = setInterval(() => fetchLive(true), ms); }
    else note("heavy page redraw paused — feed/dmesg/logs still live", "warnl");
  };
  // interpretation feed: always-on light poll (diff-only, no heavy redraw);
  // task 224: the handle is kept so browse mode can pause/resume the whole
  // scheduler (no interval exists while a saved dump is on screen).
  lightTimer = setInterval(() => { if (!document.hidden) fetchLive(false); }, 2000);
  // live dmesg tail (GPU-relevant lines)
  async function dmesgTick() {
    try {
      const r = await fetch("/api/dmesg", { cache: "no-store" });
      const j = await r.json();
      if ((j.tail || []).length) {
        D.dmesg_tail = j.tail.join("\n");   // keep renderStatic in sync
        const el = document.getElementById("dmesg");
        if (el) uiPaint("dmesg", el, j.tail.map(esc).join("\n"));
      }
    } catch (e) {}
  }
  dmesgTick();
  setInterval(() => { if (!document.hidden) dmesgTick(); }, 2000);

  // ============================ TAB PANES ============================
  const $ = id => document.getElementById(id);
  async function jget(url) { const r = await fetch(url, {cache: "no-store"}); return r.json(); }
  async function jpost(url, body) {
    const r = await fetch(url, {method: "POST", headers: {"Content-Type": "application/json"},
                                body: JSON.stringify(body)});
    return r.json();
  }

  // ---------- Glitch & Burn pane ----------
  $("tab-glitch").innerHTML = `
    <div class="card" id="gb-target">
      <div class="bhead"><div><div class="bname">Glitch &amp; Burn</div><div class="note">Plan, hunt, burn and flash</div></div>
        <div class="bacts stgo"><label>Target<select id="gb-gpu"><option>scanning…</option></select></label>
        <span class="pill" id="gb-gpustate">checking…</span>
        <span class="pill" id="gb-gpuserial">—</span></div></div>
      <div class="verdict warnv" id="gb-follow" style="display:none;margin-top:8px"></div>
    </div>
    <div class="card verdict" id="gb-brickwarn" style="margin-top:12px">
      <b class="bad">Burning is permanent. A wrong burn can destroy your card, and there is no undo.</b>
      <div class="note" style="margin-top:4px">You can burn only while the golden window of this card is open. The hunt opens it. Check every record before you burn. The developers accept no responsibility for damaged cards.</div>
    </div>
    <div class="card" id="gb-policy" style="margin-top:12px">
      <h3>Fuse space</h3>
      <div class="note" style="margin-bottom:10px">Every burn uses up free rows, and a used row can never be freed. The console places planned changes in the burn zone by itself.</div>
      <div class="card verdict warnv" id="policy-dump-banner" style="display:none;margin-bottom:8px"></div>
      <div class="ffmap" id="gb-ffmap"></div>
      <div class="frow" style="margin-top:8px">
        <span class="pill" id="gb-budget">scanning FF region…</span>
        <span class="pill" id="gb-rowhint">row —</span>
      </div>
      <details class="how"><summary>Rules for records you enter yourself</summary><ol class="rules">
        <li><b>Check every value</b> against the defective parts of your own card. A blind burn can destroy it.</li>
        <li><b>Burn only into blank rows of the burn zone.</b> On a stock card the record area is rows 222 to 487. Rows above its end hold startup instructions, and a record burned there can destroy the card.</li>
        <li><b>Leave the buffer after the last factory record free,</b> so new records cannot disturb the factory ones.</li>
        <li><b>Leave the end of the zone free for corrections.</b> A wrong value can only be corrected by a later record, because the last record for a block wins.</li>
        <li><b>The number of tries is limited</b> to the free rows shown above, corrections included.</li>
        <li><b>Keep the SM reserve free,</b> so you can switch off units that turn out to be bad.</li>
        <li><b>Never burn a value with bit 5 set.</b> It marks records as invalid and can cut off all records after it. The console refuses it.</li>
      </ol></details>
    </div>
    <div class="card" id="gb-burn" style="margin-top:12px">
      <h3>Row probe (read-only)</h3>
      <div class="note">Tests a single record without burning it.</div>
      <div class="frow">
        <div class="field"><label>target row</label><input type="number" id="gb-row" placeholder="row — pick from Fuse Explorer or FF audit" min="0" max="487" style="width:170px"></div>
        <div class="field"><label>value source</label>
          <select id="gb-srcmode">
            <option value="typed">typed hex</option>
            <option value="dump">from dump row</option>
          </select></div>
        <div class="field" id="gb-typedwrap"><label>value (hex)</label><input type="text" id="gb-value" placeholder="0x…" class="mono" style="width:120px"></div>
        <div class="field" id="gb-dumpwrap" style="display:none"><label>source row in dump</label><input type="number" id="gb-srcrow" placeholder="first blank FF row (≥222)" min="0" max="487"></div>
        <label class="checkline"><input type="checkbox" id="gb-mirror"> burn mirror row too <span class="note">(the next row as well. Off by default, because the tested plans burned one row per record)</span></label>
      </div>
      <div class="frow">
        <button class="btn" id="gb-check">Check row &amp; guards</button>
        <button class="btn" id="gb-preview" title="read-only burn preview: FF decode, last-wins collision scan, partial-landing hazards — works any time (no window/arm/token; CMD_READ is gated by FUSECTRL_PLM, not EFP)">Preview burn (read-only)</button>
      </div>
      <div id="gb-srcdecode" class="note"></div>
      <div id="gb-previewresult" class="note" style="margin-top:6px"></div>
      <div id="gb-checkresult" class="note"></div>
      <div class="frow" style="margin-top:10px">
        <span class="note">To burn it, add it under <b>Burn queue</b> below.</span>
        <span class="pill warnl" id="gb-editwarn" style="display:none">payload edited — re-check</span>
      </div>
    </div>
    <div class="card" id="gb-plan" style="margin-top:12px">
      <h3>Master burn plan</h3>
      <div class="note" style="margin-bottom:8px">Every permanent change planned for this card,
      in the same groups as Simple mode. Nothing burns from this list until you queue it,
      check it and type BURN.</div>
      <div class="frow">
        <button class="btn" id="plan-sel-all" title="tick every row except the optional extras">Select all</button>
        <button class="btn" id="plan-sel-none" title="untick every row">Select none</button>
        <button class="btn go" id="plan-queue-all">Queue the full plan</button>
        <span class="note" id="plan-summary">…</span>
      </div>
      <div id="plan-rows"></div>
      <div class="note" style="margin-top:8px">Burn order is fixed whatever the grouping: option bits first,
      then fuse records in row order, boot instructions last. Changes already on the card start unticked.</div>
      <div class="frow" style="margin-top:10px; align-items:end">
        <div class="field"><label for="plan-devid">Use a different device ID</label>
          <input type="text" id="plan-devid" value="" class="mono" style="width:120px" placeholder="e.g. 0x20F1"></div>
        <button class="btn" id="plan-devid-add">Use this ID instead</button>
        <span class="note" id="plan-devid-note"></span>
      </div>
      <div class="note" style="margin-top:4px">The A100 ID (0x20B5) is already in the plan above, so leave this
      empty unless you want another ID. Yours takes the A100 ID's place in the queue. The change is permanent and
      the card needs a VBIOS made for that ID. 0x20B5 is the only ID we have tested.</div>
    </div>
    <div class="card" id="tag-legend" style="margin-top:12px">
      <details>
        <summary style="cursor:pointer"><h3 style="display:inline-flex;margin:0">What the labels mean</h3></summary>
        <div class="note" style="margin-top:8px"><b>Status</b> says where a change stands on your card. <b>Confidence</b> says what is known about its value. Point at a label to see its source.</div>
        <div style="margin-top:8px">
          <span class="tag ready-tag">Ready to burn</span> <span class="note">not on this card yet; ready to queue — nothing has been written; the row shown is where it lands if you queue it.</span><br>
          <span class="tag queued-tag">Queued</span> <span class="note">already in the burn queue — the row shown is its allocated landing.</span><br>
          <span class="tag set-tag">Already set on this card</span> <span class="note">this card already holds this word — burning it would change nothing.</span><br>
          <span class="tag set-tag">Already done on this card</span> <span class="note">the retarget this step would write is already recorded on this card — burning it again changes nothing.</span><br>
          <span class="tag over-tag">Overridden at row N</span> <span class="note">a later burn of the same block wins at boot (last-wins) — this word needs re-burning after row N.</span><br>
          <span class="tag unver-tag">Not confirmed</span> <span class="note">no provenance metadata reached this row — copy the tested value as-is or skip; do NOT recompute it.</span><br>
          <div class="note" style="margin-top:6px">This tool changes fuses permanently. All unlock values are experimental — the levels below describe only the evidence that exists.</div>
          <span class="tag vhere-tag">Verified</span> <span class="note">— Confirmed by a real burn and a matching read-back in your own burn history.</span><br>
          <span class="tag velse-tag">Field-tested</span> <span class="note">— Recorded as burned on other hardware that survived, per the burn records shipped with this tool.</span><br>
          <span class="tag guide-tag">Untested</span> <span class="note">— Comes from the unlock guide data shipped with this tool; no burn of this exact value is on record.</span><br>
          <span class="tag derived-tag">Calculated</span> <span class="note">— Worked out from this card's current readings; specific to your card.</span>
        </div>
      </details>
    </div>
    <div class="card" id="gb-campaign" style="margin-top:12px">
      <h3>Hunt</h3>
      <div class="note">Sends short voltage dips until the lock of the card opens. Nothing permanent happens here. The card restarts at every attempt.</div>
      <div class="gbgrid">
        <div class="field"><label>v_dip mV</label><input type="number" id="gc-vdip" value="354"></div>
        <div class="field"><label>pulses</label><input type="number" id="gc-pulses" value="3"></div>
        <div class="field"><label>pw µs</label><input type="number" id="gc-pw" value="198"></div>
        <div class="field"><label>gap µs</label><input type="number" id="gc-gap" value="150"></div>
        <div class="field"><label>delay</label><input type="number" id="gc-delay" value="117"></div>
        <div class="field"><label>t_dip µs</label><input type="number" id="gc-tdip" value="-60" title="dip timing vs PEX_RST release; -60 = our proven regime, +50 = The Lab in-window claim (unverified here)"></div>
        <div class="field"><label>v_restore mV</label><input type="number" id="gc-vrestore" value="750" min="500" max="787" title="voltage between and after the dips; the card's stock level is 787.5 mV"></div>
        <div class="field"><label>Cooldown s</label><input type="number" id="gc-cooldown" value="1" step="1" min="0" max="120"></div>
        <div class="field"><label>max attempts</label><input type="number" id="gc-max" value="100"></div>
        <div class="field"><label>v_dip strategy</label>
          <select id="gc-strategy">
            <option value="fixed">fixed v_dip</option>
            <option value="adaptive" selected>adaptive 3D (v_dip · delay · pw)</option>
          </select></div>
        <div class="field"><label>adaptive v min mV</label><input type="number" id="gc-vmin" value="300"></div>
        <div class="field"><label>adaptive v max mV</label><input type="number" id="gc-vmax" value="380"></div>
      </div>
      <div class="frow gbmid">
        <label class="note" style="user-select:none" title="After the first 60 shots, the adaptive search gives regular turns to one short pulse: 82 µs, no delay, t_dip -58, v_restore 780, 312-356 mV, 4 s rest. A user reported it opens cards the three-pulse search does not."><input type="checkbox" id="gc-short" checked> also try short single pulses</label>
        <button class="btn" id="t51-lab-preset" title="The Lab / allspark claim: arming dip fires +50 us AFTER PEX_RST release, single pulse only. Our card's proven regime is 3 pulses at -60 us — this preset is for bounded A/B sweeps, not a replacement.">Lab in-window single-pulse (UNVERIFIED here)</button>
        <span class="note" id="t51-preset-note"></span>
      </div>
      <div class="frow gbmid gbline">
        <div class="field"><label>pico port</label><select id="gc-port"><option>scanning…</option></select></div>
        <button class="btn" id="gc-ports-refresh" title="rescan serial ports">⟳ rescan</button>
        <button class="btn" id="gc-flash" title="Flash firmware into the Pico 2 from the console: sends 'b' to the selected port (firmware BOOTSEL reboot), waits for the RP2350 drive, writes the .uf2 stored on this host (firmware/build/pwmvid.uf2 — build it on a workstation and scp it over), then reads the firmware banner back and shows it. The board reboots into the new firmware by itself.">⚡ Flash Pico 2</button>
        <span class="note" id="gc-portnote"></span>
        <span class="note" id="gc-flashstate"></span>
        <div class="note" style="flex-basis:100%"><b class="warn">New Pico?</b> Flash it before you connect it to the card. A Pico that still holds another program can send the wrong signals to the card.</div>
        <div class="field"><label>Goldilocks window</label>
          <select id="gc-hold" title="keep the glitch window open when the campaign hits Goldilocks (skip the VRM revert). Misses/stops always revert.">
            <option value="hold" selected>hold open — no revert (default)</option>
            <option value="revert">auto-revert VRM</option>
          </select></div>
      </div>
      <div class="frow gbmid gbline">
        <button class="btn go" id="gc-start">▶ Start the hunt</button>
        <button class="btn danger" id="gc-stop" disabled>■ Stop</button>
        <button class="btn" id="gc-revert" disabled title="hand PMBus control back — closes a held window without a cold boot">⟲ Revert VRM</button>
        <span class="pill" id="gc-state">idle</span>
        <label class="note" style="margin-left:10px;user-select:none" title="keep pinned to the newest line; uncheck to read older lines freely"><input type="checkbox" id="gc-autoscroll" checked> autoscroll</label>
        <label class="note" style="margin-left:10px;user-select:none" title="capture the NVVDD rail waveform after every shot (needs an ADC/DEBUG pico firmware; adds ~7 s per shot)"><input type="checkbox" id="gc-trace"> rail trace per shot</label>
      </div>
      <div class="chips" id="gc-chips"></div>
      <div class="logbox" id="gc-log">— campaign log —</div>
    </div>
    <div class="card" id="gc-scope-card" style="margin-top:12px">
      <h3>Glitch hunt &amp; shots <span class="note" id="obs-note">no hunt yet</span></h3>
      <div class="chips" id="obs-strip"><span class="note">The result of every attempt appears here.</span></div>
      <div class="htiles" id="obs-kpis"><span class="note" id="obs-none">Start a hunt above to see it.</span></div>
      <div class="hchart" id="obs-chart-card" style="display:none"><div class="hchead"><b>Voltage and result of each shot</b><div class="hlegend" id="obs-legend"></div></div><div id="obs-chart"></div></div>
      <div id="obs-table-wrap" class="hscroll" style="display:none" tabindex="0" aria-label="Latest shots"></div>
      <div id="obs-adc-block" style="display:none">
      <div class="frow" style="margin:10px 0 6px">
        <label class="note">rate</label>
        <select id="scope-hz"><option value="100">100 S/s</option><option value="500">500 S/s</option><option value="1000" selected>1 kS/s</option><option value="5000">5 kS/s</option></select>
        <label class="note" style="margin-left:8px">window</label>
        <select id="scope-win"><option value="1">1 s</option><option value="5">5 s</option><option value="30" selected>30 s</option><option value="120">120 s</option></select>
        <button class="btn go" id="scope-start" style="margin-left:8px">▶ live scope</button>
        <button class="btn" id="scope-stop" disabled>■ stop</button>
        <span class="pill" id="scope-state">idle</span>
      </div>
      <canvas id="scope-live" width="900" height="220" style="width:100%;background:#0b0f14;border:1px solid #333;border-radius:6px"></canvas>
      <div class="note" style="margin:4px 0 6px">live NVVDD stream from the pico (stops automatically when a campaign starts)</div>
      <canvas id="scope-wave" width="900" height="180" style="width:100%;background:#0b0f14;border:1px solid #333;border-radius:6px"></canvas>
      <div class="note" id="scope-note" style="margin:4px 0 2px">per-shot ADC trace (measured)</div>
      <div class="note" style="margin:4px 0 2px">idle rail voltage (live poll when no campaign runs)</div>
      <canvas id="scope-rail" width="900" height="50" style="width:100%;background:#0b0f14;border:1px solid #333;border-radius:6px"></canvas>
      </div>
    </div>
    <div class="card" id="gb-queue" style="margin-top:12px">
      <h3>Burn queue</h3>
      <div class="note"><b>The queue is what burns,</b> not the ticks in the plan. All records burn together in one open window.</div>
      <div class="frow gbmid">
        <button class="btn danger" id="bq-armburn" disabled style="font-size:14px; padding:8px 18px">⚡ Arm &amp; burn queue (0)</button>
        <button class="btn" id="bq-check" title="read-only full-queue check (burn order, placement policy, RCHK repair-array gate, live row values, collisions) — a PASS unlocks Arm & burn for this EXACT queue for 5 minutes; any queue edit re-locks it">Check queue</button>
        <span class="pill" id="bq-window" title="authoritative burn-window verdict from the live register poll (/api/live window checks) — the campaign HELD chip shows this SAME state">burn window: …</span>
        <span class="note" id="bq-reason"></span>
      </div>
      <div id="queue-rows" class="queue-rows"></div>
      <div class="frow gbline" style="align-items:end">
        <div class="field"><label>custom record — row</label>
          <input type="number" id="cq-row" placeholder="row — first free FF row" min="222" max="487"></div>
        <button class="btn" id="cq-firstfree" title="fill row with the first blank FF row (≥222) in the loaded dump">first free FF row</button>
        <div class="field"><label>value (hex FF record)</label>
          <input type="text" id="cq-value" placeholder="0x… FF record" class="mono" style="width:120px"></div>
        <button class="btn" id="cq-add">+ Add custom record</button>
        <label class="checkline"><input type="checkbox" id="cq-mirror"> mirror each</label>
        <button class="btn" id="queue-clear">clear queue</button>
      </div>
      <div id="cq-decode" class="note"></div>
    </div>
    <div class="card" id="vb-card" style="margin-top:12px">
      <h3>VBIOS flash</h3>
      <div class="note">Writes a VBIOS file to the card. Unload the NVIDIA driver first. The console always saves and checks a backup of the current VBIOS before it flashes.</div>
      <div class="frow gbmid">
        <label class="note" for="vb-gpu">target GPU</label>
        <select id="vb-gpu" title="nvflash targets this GPU (--pcisegbus); synced with the console-wide card selection"></select>
        <span class="pill" id="vb-driver">modules: …</span>
        <button class="btn danger" id="vb-unload" style="display:none">Unload nvidia modules</button>
        <span class="pill" id="vb-nvflash">nvflash: …</span>
      </div>
      <div class="frow gbmid gbline">
        <button class="btn" id="vb-pick">📁 Choose ROM…</button>
        <span class="note" id="vb-rom">no ROM selected</span>
      </div>
      <div class="frow gbmid">
        <button class="btn" id="vb-backup" title="nvflash --save into the state dir; verified non-empty and not all-00/FF">💾 Save current VBIOS</button>
        <label class="checkline" title="optional — NOT required for this card's flash (owner, 2026-11-27); tick only if nvflash reports protected regions"><input type="checkbox" id="vb-protectoff"> run nvflash --protectoff first</label>
        <button class="btn danger" id="vb-flash" disabled>⚡ Flash selected ROM</button>
        <button class="btn" id="vb-refresh" title="re-read driver state, nvflash, backups">⟳</button>
      </div>
      <div class="note" id="vb-backupinfo" style="margin-top:6px"></div>
      <div class="note" id="vb-warn" style="margin-top:4px"></div>
      <div id="vb-live"></div><div class="logbox" id="vb-log" style="margin-top:8px">No flash or backup yet on this page.</div>
      <details class="how"><summary>Technical details</summary><div>nvflash runs with <code>--auto --overridesub --nopowerchk --allowdowngrade</code> on the selected card only (<code>--pcisegbus</code>). After the device ID change the subsystem ID differs from the file. That is expected, and <code>--overridesub</code> allows it. All four driver modules must be unloaded: nvidia, nvidia_uvm, nvidia_modeset and nvidia_drm.</div></details>
    </div>
    <div class="card" id="ir-card" style="margin-top:12px">
      <h3>InfoROM flash</h3>
      <div class="note">Writes the identity and ECC settings of the card. <b>A bad InfoROM is very hard to repair, because the card has no second copy.</b> Unload the NVIDIA driver first. The console always saves a backup, and reads the card back after the write.</div>
      <div class="frow gbmid">
        <label class="note" for="ir-gpu">target GPU</label>
        <select id="ir-gpu" title="nvflash targets this GPU (--pcisegbus); synced with the console-wide card selection"></select>
        <span class="pill" id="ir-driver">modules: …</span>
        <button class="btn danger" id="ir-unload" style="display:none">Unload nvidia modules</button>
        <span class="pill" id="ir-nvflash">nvflash: …</span>
        <span class="pill" id="ir-ids">card ids: …</span>
      </div>
      <div class="frow gbmid gbline">
        <button class="btn" id="ir-pick">📁 Choose InfoROM (.ifr)…</button>
        <span class="note" id="ir-file">no .ifr selected</span>
      </div>
      <div class="frow gbmid">
        <button class="btn" id="ir-backup" title="nvflash --saveinfo into the state dir; verified non-empty and not all-00/FF">💾 Save current InfoROM</button>
        <label class="checkline" title="apply the proven 2-byte identity patch to a COPY when the image device-id disagrees with the card"><input type="checkbox" id="ir-patchids"> patch ids on mismatch</label>
        <button class="btn danger" id="ir-flash" disabled>⚡ Flash selected InfoROM</button>
        <button class="btn" id="ir-ecc" title="patch_inforom.py apply --enable-ecc (vendored, 0x20B5-patched): dry-run first, then flash; picks the backup dir in the browser">🔐 InfoROM patch for ECC</button>
        <button class="btn" id="ir-eccreset" title="Clears the ECC error counters. It repairs nothing. The driver must be unloaded, and a full InfoROM backup is saved first.">Reset ECC error counters</button>
        <button class="btn" id="ir-refresh" title="re-read driver state, nvflash, backups, card ids">⟳</button>
      </div>
      <div class="note" id="ir-backupinfo" style="margin-top:6px"></div>
      <div class="note" id="ir-warn" style="margin-top:4px"></div>
      <div id="ir-live"></div><div class="logbox" id="ir-log" style="margin-top:8px">No flash or backup yet on this page.</div>
      <details class="how"><summary>Technical details</summary><div>nvflash runs with <code>--saveinfo</code> for the backup and <code>--auto --noconfirm --flashinforom</code> for the write, on the selected card only. The flash counts as done only when the card reads back byte-identical. A file made for another device ID is refused unless <b>patch ids on mismatch</b> is ticked. The console then changes the ID bytes in a copy (byte 136 and the 16-bit value at byte 140) and flashes the copy.</div></details>
    </div>
    <div class="card" id="t51-neverwrite" style="margin-top:12px">
      <h3>Values that must never be written</h3>
      <div class="note">Reported by other users. The console refuses these writes when it checks a plan and again right before a burn. <span class="pill warnl">The Lab · unverified here</span></div>
      <div id="t51-neverwrite-body">Loading…</div>
    </div>
    <details class="card" id="t51-reset-cheat" style="margin-top:12px">
      <summary>What each kind of reset clears</summary>
      <div class="gtwrap" style="margin-top:10px"><table class="gtab still">
        <tr><th>Reset</th><th>Clears</th><th>Does not clear</th><th>Source</th></tr>
        <tr><td><b>FLR</b> (function level reset)</td>
          <td>little — the GFW-side state largely survives</td>
          <td>glitched fuse-latch state; FSP latch; XVE errors</td>
          <td><span class="pill warnl">The Lab · unverified here</span></td></tr>
        <tr><td><b>SBR</b> (secondary bus reset)</td>
          <td>HS write engine state; booter halts re-run from 0x15</td>
          <td>glitched fuse-latch state; FSP latch; XVE errors</td>
          <td><span class="pill warnl">The Lab · unverified here</span>
            <div class="note">It has physically damaged a test card. Do not use it.</div></td></tr>
        <tr><td><b>cold power cycle</b> — PSU off AND unplugged</td>
          <td>glitched state, FSP latch, XVE errors</td>
          <td>burned fuses (OTP is permanent)</td>
          <td><span class="pill okl">verified here</span></td></tr>
      </table></div>
      <div class="note" style="margin-top:6px">A normal restart is none of these, because the card keeps its power.
      <code>nvidia-smi -r</code> does not work on this card
      <span class="pill okl">verified here</span></div>
    </details>
    <div class="dangerstrip">
      <b>Before each write</b> the console checks again that you confirmed the burn, that the value only adds bits,
      that the row still holds what the plan expects, and that the window of this card is open.
      <b>After a burn</b> do a cold restart, run a new full dump and compare it with your plan.
      Do not run a full dump during a hunt.
    </div>`;
  renderNeverWrite();

  let armToken = null, armExpiry = 0, payloadChecked = null;
  let targetBdf = null;
  let windowOk = false;           // live burn-window verdict (poller / fresh check)
  let goldilocksNow = false;      // /api/gpus 4-check state — the SAME gate
                                  // the server's arm_api enforces; the 9-check
                                  // burn-window pill stays informational
                                  // (FUSECTRL_PLM decays seconds after
                                  // Goldilocks on some cards, but the
                                  // in-process burn re-checks it at the
                                  // millisecond it matters)
  // task 67 (UX66 F3): ONE authoritative burn-window state, computed once
  // per /api/live poll and consumed by every window widget (bq-window pill,
  // campaign HELD chip). OPEN = all window checks
  // Truthful burn-window indicator: OPEN = every live window check passes,
  // closed = anything fails (binary by owner decision — decay simply shows
  // as OPEN flipping to closed on the next 2 s poll). ONE poll computes
  // windowState; every window widget renders from it — no second truth.
  let windowState = {state: "n/a", bad: []};
  let campaignRunning = false;    // gates Arm & burn while a campaign owns the card
  let burnResults = null;         // row -> result from stats.burned (null = no burn campaign seen)
  let burnPending = false;        // burn campaign running: queued rows without a result show pending
  let burnResultsSig = "";
  // burn history: (row,word)/word Sets from /api/burn/history (the fsync'd
  // journal). The queue's prune source of record across page reloads and
  // server restarts — a verified burn is permanent, the campaign state is not.
  let histWords = new Set(), histRows = new Set(), histTimer = 0;
  async function loadBurnHist() {
    try {
      // task-129d: the prune source gains the selection-bound channel
      // (same histSelQs the guide uses — one selection, both callers).
      // A chip-stamped event from the ?chip= answer is POSITIVELY
      // attributed (server-exact); the bench view keeps contributing only
      // serial-positive events — keyless legacy rows still never prune
      // alone (122 A1 §8; the dump-presence backstop covers them).
      const selQ = (typeof histSelQs === "function")
        ? histSelQs() : {qs: "", exact: false};
      const calls = [jget("/api/burn/history")];
      if (selQ.qs) calls.push(jget("/api/burn/history" + selQ.qs));
      const res = await Promise.all(calls);
      const h = res[0], hs = res.length > 1 ? res[1] : null;
      const mine = (D && D.serial) || null;
      histWords = new Set(); histRows = new Set();
      const add = e => { histWords.add(e.word >>> 0);
                         histRows.add(e.row + ":" + (e.word >>> 0)); };
      (h.events || []).forEach(e => {
        // Only events positively attributed to THIS card may prune. A null
        // serial predates serial tagging — provenance unknown, possibly a
        // different card in the same slot; the dump-presence backstop in
        // pruneBurnedQueue covers genuine burns on the current card anyway.
        // And with NO serial of our own (no card / no dump loaded) NOTHING
        // is attributable — another card's tagged burns must not prune.
        if (!mine || e.serial !== mine) return;
        add(e);
      });
      if (hs && Array.isArray(hs.events)) hs.events.forEach(e => {
        // 141 HIT-1: wholesale folding is legal ONLY for the ?chip=
        // answer (server-exact: every event positively attributed to
        // THIS chip). The ?bdf= answer is SLOT history — a serial-tagged
        // event of the slot's PREVIOUS occupant rides it, and events
        // with no bdf stamped pass the server filter unconditionally —
        // so the fallback goes through the same positive-serial rule as
        // the bench view above (with no serial of our own NOTHING is
        // attributable; the 122 A1 §8 guard must not be defeated by a
        // slot-channel fold).
        if (!selQ.exact && (!mine || e.serial !== mine)) return;
        add(e);
      });
      pruneBurnedQueue({running: campaignRunning});
    } catch (e) {}
  }
  let queueVerdicts = {};         // "row:value" -> Check-queue preview verdict (UX66 F5-lite)
  let checkFp = null;             // preview gate: fingerprint of the LAST
                                  // queue that PASSED /api/burn/check_queue;
                                  // any queue edit clears it (server re-
                                  // verifies the exact queue at start)
  let checkAt = 0;                // when that check passed (ms)
  const checkRanOut = () => !!checkFp && Date.now() - checkAt > checkFreshMin * 60000;
  let checkFreshMin = 5;          // 227d F19: freshness window (min) the last
                                  // passing check granted — quoted by the
                                  // unlocked #bq-reason line

  // B6: the Check verdict binds to the exact payload — any edit to the burn
  // inputs invalidates it (the check IS the safety contract).
  function invalidateChecked() {
    if (!payloadChecked) return;
    payloadChecked = null;
    $("gb-editwarn").style.display = "";
  }

  // ---- burn queue (suggested + custom records) ----
  // All queued records burn in ONE campaign pass (service supports records[]).
  // burnQueue itself is declared as `var` in the page script (task 35c) so
  // the proposed panel and this script share one binding.
  const encFF = (ch, off, data) => ((ch & 0x3F) | ((off & 0x3FF) << 6) |
    ((data & 0xFFFF) << 16)) >>> 0;
  // Decode a record's effect for humans: which units it acts on, disable→what.
  const FF_FIELD = [{ blk: 8, w: 0xFF, name: "GPC" }, { blk: 19, w: 0xFFF, name: "FBP" }];
  function ffEffect(word) {
    const ch = word & 0x1F, off = (word >> 6) & 0x3FF, data = (word >>> 16) & 0xFFFF;
    const mask = (data >> 3) & 0xFFFFFF;
    for (const f of FF_FIELD) {
      if (ch === 1 && off === f.blk) {
        const bits = [];
        for (let i = 0; i < 16; i++) if ((mask >> i) & 1) bits.push(f.name + i);
        return { key: `chain1·off${f.blk}`, field: f.name, mask, bits, width: f.w };
      }
    }
    if (ch === 1 && off >= 11 && off <= 15) {
      // chain1 offs 11–15: OPT_TPC_GPC{g}_DISABLE live at GLOBAL bit
      // 187+8g (ray schema, plane FF) — word = bit//16, so one 16-bit word
      // can straddle two or three GPC fields. Name every field it touches;
      // full field → "GPCg", partial → "TPC_GPCg(lo-hi)" (TPC indices).
      const names = [];
      for (let g = 0; g < 8; g++) {
        const lo = 187 + 8 * g, wlo = off * 16, whi = wlo + 15;
        if (lo + 7 < wlo || lo > whi) continue;
        const t0 = Math.max(lo, wlo) - lo, t1 = Math.min(lo + 7, whi) - lo;
        names.push(t0 === 0 && t1 === 7 ? "GPC" + g : `TPC_GPC${g}(${t0}-${t1})`);
      }
      if (off === 15) names.push("PES(0-4)");  // OPT_PES_DISABLE bit 251 spills in
      return { key: `chain1·off${off} ${names.join("·")}`, field: "TPC",
               mask: data, bits: [] };
    }
    if (ch === 1 && (off === 5 || off === 6)) {
      return { key: `chain1·off5+6 (FBPA split)`, field: "FBPA", mask, bits: [], two: off };
    }
    if (ch === 2 && (off === 37 || off === 38)) {
      return { key: `chain2·off${off} DEVID`, field: "DEVID", devid: (data >> 1) >>> 0, bits: [] };
    }
    return { key: `chain${ch}·off${off}`, field: null, mask, bits: [] };
  }
  // ---- task 32: per-burn selection (shared across the plan lists) ----
  // planSel/groupSel hold ONLY explicit user choices; the default for any
  // word is "selected, unless it is already EFFECTIVE under last-wins"
  // (lastWinsStatus state "present" → default OFF; "superseded" or absent
  // → default ON). Opt-in groups (task 221b: iff-retarget-p2p) default
  // OFF until ticked. The INTENDED-state panel and this card share planSel
  // — same words, one state, no divergence.
  const planSel = {};
  const groupSel = {};   // opt-in group checkbox choices (group id -> bool)
  function planWordSelected(word) {
    const k = String(word >>> 0);
    if (k in planSel) return planSel[k];
    // a card that already carries an ID someone chose keeps it by default
    if (isIdWord(word)) {
      const id = cardDevidFromDump();
      if (id !== null && ![0x20C2, 0x2082, 0x20B5].includes(id)) return false;
    }
    const st = lastWinsStatus(word);
    return !(st && st.state === "present");
  }
  function setPlanWordSelected(word, on) {
    planSel[String(word >>> 0)] = on;
    renderQueue();
    renderProposedBurns();   // keep the INTENDED-state panel in step
  }
  function setAllPlanWordsSelected(on) {
    for (const e of masterPlanEntries()) {
      // an optional extra is only ever ticked by its own box: "Select all"
      // once queued the P2P pair while its tick still showed empty
      if (on && e.optIn) continue;
      if (e.row === undefined) planSel[String(e.word)] = on;
      else planSel["k:" + e.key] = on;
    }
    renderQueue();
    renderProposedBurns();
  }
  // task 221b (unification phase 2): the master burn plan IS the server's
  // registry plan — GET /api/master_plan (task 221a). null = not fetched
  // yet; {__error} = the fetch or the server refused (fail-closed: the
  // plan panel shows the refusal and NEVER falls back to a client-side
  // recipe — the old __ADVANCED__ embed and its advEffWord per-die
  // recomputation are deleted, not adapted).
  let MASTER_PLAN = null;
  // task 231 FIX1: transient-busy waiting state. PLAN_WAIT_T0 marks when
  // the current wait began; after the 5 min cap the auto-retry stops and
  // the face offers a manual Retry button.
  let PLAN_WAIT_T0 = 0, PLAN_WAIT_TIMER = null;
  const PLAN_WAIT_CAP_MS = 300000;
  function planWaitCapped() {
    return PLAN_WAIT_T0 > 0 && (Date.now() - PLAN_WAIT_T0) > PLAN_WAIT_CAP_MS;
  }
  // task 222: fetch generation — a ?dir= answer for a dump the user has
  // already left must never land over the newer (live or other-dump) plan.
  let MASTER_PLAN_SEQ = 0;
  function suggestPlan() {
    const sh = D.shadow || {};
    const gpcDef = sh.GPC_DEFECTIVE ?? 0, gpcDis = sh.GPC_DISABLE ?? 0;
    const fbpDef = sh.FBP_DEFECTIVE ?? 0, fbpDis = sh.FBP_DISABLE ?? 0;
    const fbpaDef = sh.FBPA_DEFECTIVE ?? 0;
    const fbpaDisEff = auditWord(AOFF.FBPA_DIS_EFF, "FBPA_DISABLE_EFF").v ??
                       (sh.FBPA_DISABLE ?? 0);
    const out = [];
    // task 38: last-wins CURRENT chain1 word per offset (mark-1 records;
    // ffDecode's ch filter drops the mark-2 factory words). Non-field bits
    // of a rewritten word are preserved — both tested cards kept off8/5
    // bits 0-2 (0b110 / 0b111) in their final words.
    const curWord = {};
    const deCur = ffDecEnd();   // words above the decoder boundary are IFF
    for (const k of Object.keys(D.rows || {})) {   // instructions, never
      const r = +k, v = D.rows[k];                 // replayed records
      if (r < 222 || r > deCur || typeof v !== "number" || v === 0 || v === 0xFFFFFFFF) continue;
      const f = ffDecode(v);
      if (f.ch === 1) curWord[f.blk] = f.data;   // rows ascend → last wins
    }
    // task 41: per-card target word for EVERY compute-unlock chain-1 block
    // (rev-40 §3) — catalog-driven placement of the SELECTED card's
    // own defect readouts at the FF field positions of FF_FIELDS (embedded
    // as ffcatdata, same source the server's plane gate uses). A field
    // whose defect readout is missing from this dump CARRIES the card's
    // current last-wins bits — never enable a unit of unknown status (the
    // Nov-24 brick class) — and is labelled in the advanced-unlocks table.
    // Non-field bits: block 5 data 0-2 preserved (both reference cards
    // kept 0b111 there); every other non-field bit → 0 (both reference
    // cards cleared block 8 data 11-15 and blocks 9/26/27 despite
    // non-zero pre-burn values). Blocks 9/26/27 carry no catalog field →
    // word 0x0000, the tested value, UNVERIFIED flag kept.
    const pd = {}, pdCarried = {};
    for (const blk of [5, 6, 7, 8, 9, 11, 12, 13, 14, 15, 16, 17, 19, 20, 23, 26, 27]) {
      let word = 0;
      const carried = [];
      for (const f of ffFieldsFor(blk)) {
        const mask = (1 << f.n) - 1;
        const v = sh[defectKey(f.name)];
        if (v != null) {
          word |= ((v >>> f.fbit0) & mask) << f.dlo;
        } else {
          word |= (((curWord[blk] ?? 0) >>> f.dlo) & mask) << f.dlo;
          carried.push(f.name);
        }
      }
      if (blk === 5) word |= (curWord[5] ?? 0) & 0x0007;
      pd[blk] = encFF(1, blk, word);
      if (carried.length) pdCarried[blk] = carried;
    }
    window.__perDieTargets = pd;
    window.__perDieCarried = pdCarried;
    // BUGFIX sn-XXXX…XXXX (bench audit): the word IS pd[8] — the same
    // catalog-derived per-die target the plane gate and advanced unlocks use.
    // The old hand-encode (gpcDef<<3 | curWord[8]&7) carried the FBPA 21-23
    // tail from the CURRENT word instead of this card's FBPA defect readout,
    // and proposed nothing when GPC bits matched but the tail differed.
    if (pd[8] !== encFF(1, 8, curWord[8] ?? 0)) {
      const bits = [];
      for (let i = 0; i < 8; i++) if (((gpcDis & ~gpcDef) >> i) & 1) bits.push("GPC" + i);
      out.push({ label: "GPC unlock", word: pd[8],
        effect: `GPC_DISABLE ${fmt(gpcDis & 0xFF)} → ${fmt(gpcDef & 0xFF)}` +
          (bits.length ? ` — re-enables ${bits.join(", ")}`
                       : " — GPC masks already equal (word keeps this " +
                         "card's FBPA 21-23 tail AND the " +
                         "OPT_NVDEC_DISABLE bits 139-143 (ga100_ff.py:123)" +
                         " — owned by the nvdec feature; the merged write " +
                         "preserves them unless the nvdec feature is " +
                         "selected)"),
        recs: gpcDef ? "re-enables every non-defective GPC" : "no defective GPCs — record would disable all (skip)" });
    }
    // TPC unlock — chain1 offs 11–15 carry OPT_TPC_GPC{g}_DISABLE at global
    // bit 187+8g (ray schema plane FF, word = bit//16). CURRENT values come
    // from the DUMP's last-wins chain1 records (NOT shadow registers); the
    // TARGET word IS pd[off] from the catalog-driven derivation above —
    // single source, so the proposal word and the advanced-unlocks eff word
    // are the same value by construction. This loop only names the TPC
    // deltas for the effect string. PES bits (word 15, data 11-15) follow
    // the same rule as every other field: derived from this card's
    // PES_DEFECTIVE when the dump has that readout, carried from the
    // current word when it does not. Reference card A ran with PES bits
    // 3-5 masked (burned 15=0xC080, 16=0x0001) while card B cleared them —
    // that difference is per-die PES defects, not a floorsweep to clear.
    const tpcCur = curWord;
    for (let off = 11; off <= 15; off++) {
      const cur = tpcCur[off] ?? 0;
      const tgt = (pd[off] >>> 16) & 0xFFFF;
      const on = [], masked = [], unknown = [];
      for (let g = 0; g < 8; g++) {
        const def = sh["TPC_DEFECTIVE_GPC" + g];
        if (def == null) { unknown.push(g); continue; }  // defects unknown — pd carries these bits
        for (let t = 0; t < 8; t++) {
          const bit = 187 + 8 * g + t;
          if ((bit >> 4) !== off) continue;
          const b = bit & 15, want = (def >> t) & 1;
          if (((cur >> b) & 1) && !want) on.push(`GPC${g} TPC${t}`);
          if (!(((cur >> b) & 1)) && want) masked.push(`GPC${g} TPC${t}`);
        }
      }
      if (tgt === cur) continue;  // word already matches target (incl. absent=0) — no proposal
      const delta = on.length ? `re-enables ${on.join(", ")}` :
                    masked.length ? `masks ${masked.join(", ")} (defective)` : "no field change";
      out.push({ label: "TPC unlock", word: encFF(1, off, tgt),
        effect: `off${off} word ${fmt(cur)} → ${fmt(tgt)}` +
          (on.length ? ` — ${on.length} TPC(s) re-enabled` : "") +
          (masked.length ? ` — ${masked.length} defective stay masked` : "") +
          (off === 15 ? (sh.PES_DEFECTIVE != null
              ? " — PES bits from this card's PES defect readout"
              : " — PES bits carried (no PES defect readout in this dump)") : ""),
        recs: delta + (unknown.length ? ` (GPC${unknown.join(",GPC")} defect words unknown — carried)` : "") });
    }
    // BUGFIX (same audit): the word IS pd[19]. The old hand-encode
    // (fbpDef<<3 | curWord[19]&7) dropped off19 data bit15 = ROP_L2 bit0 —
    // on a die with ROP_L2 bit0 defective that word ENABLES dead silicon
    // (the server plane gate refuses it, but the card displayed it clean).
    if (pd[19] !== encFF(1, 19, curWord[19] ?? 0)) {
      const bits = [];
      for (let i = 0; i < 12; i++) if (((fbpDis & ~fbpDef) >> i) & 1) bits.push("FBP" + i);
      // rev-123 B1: GB per FBP from the card's OWN strap identity
      // (ceilings.per_fbp_gb) — never a ×8 default; unknown strap ->
      // the honest phrase, never an invented GB number.
      const capF = (D && D.ceilings) || {};
      const perFbp = typeof capF.per_fbp_gb === "number" ? capF.per_fbp_gb : null;
      const gb = perFbp !== null ? bits.length * perFbp : null;
      out.push({ label: "FBP unlock", word: pd[19],
        effect: `FBP_DISABLE ${fmt(fbpDis & 0xFFF)} → ${fmt(fbpDef & 0xFFF)}` +
          (bits.length ? ` — re-enables ${bits.join(", ")}` +
            (gb !== null ? ` (+${gb} GB)`
             : ` (capacity unknown — ${capF.mem_note || "HBM strap not decoded"})`)
                       : " — FBP masks already equal (word carries ROP_L2 bit0 from this card's defect readout)"),
        recs: gb !== null ? `+${gb} GB VRAM from healthy-but-floorswept stacks`
              : bits.length ? "VRAM from healthy-but-floorswept stacks — capacity unknown (HBM strap not decoded)"
              : "no healthy FBP held off — nothing to gain" });
    }
    // BUGFIX (same audit): FBPA (global 107-130) lives at off6 data 11-15
    // (FBPA 0-4, sharing the word with FBIO 13-23), off7 data 0-15
    // (FBPA 5-20) and off8 data 0-2 (FBPA 21-23, carried by the GPC word).
    // The old branch hand-encoded off5/off6 with defect<<3 — off5/6 is the
    // FBIO plane; that pair left defective FBPA bits enabled and wrote
    // FBPA values into FBIO positions. Words are now pd[6]/pd[7], proposed
    // independently when they differ from last-wins.
    {
      const fbWords = [6, 7].filter(b => pd[b] !== encFF(1, b, curWord[b] ?? 0));
      if (fbWords.length) {
        const bits = [];
        for (let i = 0; i < 24; i++) if (((fbpaDisEff & ~fbpaDef) >> i) & 1) bits.push("FBPA" + i);
        out.push({ label: `FBPA unlock (${fbWords.length} word${fbWords.length > 1 ? "s" : ""})`,
          pair: fbWords.length > 1, words: fbWords.map(b => pd[b]),
          effect: `FBPA_DISABLE ${fmt(fbpaDisEff & 0xFFFFFF)} → ${fmt(fbpaDef & 0xFFFFFF)}` +
            (bits.length ? ` — re-enables channels ${bits.join(", ")} (belong to the FBP unlock — burn together)` : " — masks already equal"),
          recs: "24-bit split field: off6 = FBPA 0-4 (+FBIO 13-23), off7 = FBPA 5-20; FBPA 21-23 tail AND OPT_NVDEC_DISABLE bits 139-143 ride the GPC word (off8; preserved while nvdec is unselected)" });
      }
    }
    // task 39/41: per-card target words for every compute-unlock offset are
    // in pd (built above, before the proposals) — advanced unlocks derive
    // from the selected card instead of burning a previous card's sample.
    return out;
  }
  // ---- Master burn plan: the SERVER's registry plan, rendered verbatim ----
  // task 221b (unification phase 2 — owner ruling: ONE burn source for both
  // modes): every group and entry below IS a payload entry of GET
  // /api/master_plan (task 221a). The page maps them into the existing
  // table UI and adds NO plan math: FF words, derived rows (iff-ss and the
  // p2p retarget pair included — never a hardcoded 484-487), feature tags,
  // provenance and blocked refusals all come from the server. The old
  // __ADVANCED__ recipe embed and its advEffWord per-die recomputation are
  // deleted, not adapted. Queueable = FF words (allocator rows via
  // /api/ff/layout, exactly as today) and fixed-row direct/IFF/retarget
  // records (payload rows). The deduplicated single-allocation discipline
  // is unchanged: one global assignRows pass over queue + selected plan.
  function masterGroups() {
    const mp = MASTER_PLAN;
    if (!mp || mp.__error) return [];
    const rows = D.rows || {};
    return (mp.groups || []).map(g => {
      const optIn = !!g.opt_in;
      const entries = (g.entries || []).map((e, i) => {
        const key = g.id + ":" + i;
        if (e.kind === "direct") {
          // payload rows: the record's own row + its factory mirror partner
          // (row^1). The primary row's target word IS the payload's after;
          // the partner gets the SAME delta bit on the partner's own current
          // word (queue mechanics — direct_policy re-derives and guards the
          // delta server-side; no row is ever hardcoded client-side).
          const delta = 1 << (e.delta_bit || 0);
          return {kind: "direct", srcKind: "direct", key, optIn, src: e,
                  rows: (e.rows || []).map(r => ({
                    row: r,
                    word: r === e.row ? (e.after >>> 0)
                          : (((rows[String(r)] || 0) | delta) >>> 0) }))};
        }
        // ff / iff / iff_patch: one word, one row. iff_patch (the p2p
        // retarget) burns the payload's AFTER word and queues as kind
        // "iff" — the server's retarget exemption stays the authority.
        const qKind = e.kind === "iff_patch" ? "iff" : e.kind;
        const word = (e.kind === "iff_patch" ? e.after : e.word) >>> 0;
        // task-221e: an FF entry's payload "row" is the planner's EXPECTED
        // landing row — informational (the payload's own zero-record note
        // says "the queue allocates the row at burn time"). The 221b
        // queueable contract binds FF target rows to the client allocator
        // over /api/ff/layout (the SAME allocator the queue uses), so FF
        // entries must carry row: undefined. Leaking the payload row here
        // turned every FF word into a fixed customRow: renderPlan only
        // fills rowOf for e.row === undefined, so every selected FF word
        // painted "NO FREE ROW" and every queued one "row ?" (key mismatch
        // r<row>w<word> vs w<word>) while the allocator itself was healthy.
        // Fixed payload rows stay iff/iff_patch-only (derived iff-ss and
        // retarget rows); zero-record FF entries already arrive row: null.
        return {kind: qKind, srcKind: e.kind, key, optIn, src: e, word,
                row: (e.kind === "ff" || e.row === null) ? undefined : e.row};
      });
      return {id: g.id, title: g.title, kind: g.kind, optIn,
              blocked: !!g.blocked, reason: g.reason || "",
              note: g.note || "", alreadyBurned: !!g.already_burned,
              refusal: g.refusal || "", refusals: g.refusals || [],
              features: g.features || [], entries};
    });
  }
  // group state line: blocked/refusal/note ride the payload verbatim
  // (fail-closed — a blocked group renders its reason, never entries).
  function masterGroupState(g) {
    const parts = [];
    if (g.blocked) parts.push(`<b class="bad">BLOCKED — fail-closed</b>`);
    if (g.reason) parts.push(esc(g.reason));
    if (g.refusal) parts.push(`refusal: ${esc(g.refusal)}`);
    if (g.alreadyBurned) parts.push(`<span class="tag ok-tag">ALREADY BURNED</span>`);
    if (g.note) parts.push(esc(g.note));
    for (const fr of (g.refusals || []))
      parts.push(`column refusal ${esc(String(fr[0]))}: ${esc(String(fr[1]))}`);
    return parts.length ? `<br><span class="note">${parts.join(" · ")}</span>` : "";
  }
  // confidence/badge from the payload's provenance metadata (R7) — never
  // a client-side confidence derivation. 227a: every word rides the
  // shared provenance mapper — raw bench-record names, batch labels and
  // the ZERO RECORD machine token never render as visible text; they
  // survive in title= tooltips (audit-on-hover) and, for the zero-record
  // rule, in a hidden audit span (the textContent channel the p60 pins
  // read — invisible to the user and to innerText).
  // task 228 D1 (owner ruling + round-2): ONE chip per row. A row that
  // writes NOTHING shows exactly ONE status chip and its provenance
  // rides title= only; confidence chips exist ONLY for rows that WILL
  // write. The class comes from the server (payload confidence = lineage
  // raised by the survival corpus, never lowered).
  const CONF_HUMAN = {
    TESTED_BENCH: "Verified",
    TESTED_ANY: "Field-tested",
    GUIDE_ONLY: "Untested",
    planner: "Calculated",
  };
  // task 230: the confidence class decides the chip COLOR too (same four
  // classes the legend renders — 1:1, no legend-only tint).
  const CONF_CLASS = {TESTED_BENCH: "vhere-tag", TESTED_ANY: "velse-tag",
                      GUIDE_ONLY: "guide-tag", planner: "derived-tag"};
  // task 228 D3: group feature chips show human short names; the raw
  // feature key rides title= only.
  const featNames = f => String(f || "").split(" + ").filter(Boolean)
    .map(n => GTITLE[n] || {sm_speed: "SM instruction speed"}[n] || n).join(", ");
  function confChip(conf) {
    const label = CONF_HUMAN[conf.cls] || CONF_HUMAN.planner;
    const cls = CONF_CLASS[conf.cls] || "derived-tag";
    return `<span class="tag ${cls}" title="${esc(conf.raw || "")}">` +
      `${esc(label)}</span>`;
  }
  function masterBadges(s, willWrite) {
    if (s.zero_record) {
      const raw = `ZERO RECORD · ${s.provenance || "batch2-tested recipe word"}`
        + " · zero-record block — the explicit batch2 union rule";
      // 227b2 R1: the audit span rides as a SIBLING of the chip, never
      // inside it (hidden-subtree innerText fallback would leak nested
      // raw tokens). Keeps the p60 d1/d2 textContent channel while the
      // chip's text stays human even unrendered.
      const audit = `<span class="prov-raw" hidden>${esc(raw)}</span>`;
      if (!willWrite) return audit;    // the status column says "already set"
      // The zero record is PENDING (card holds something else): the row
      // WILL write — one confidence chip, raw lineage in its tooltip.
      const conf = s.confidence
        ? {cls: s.confidence.cls,
           raw: raw + " · " + (s.confidence.raw || "")} : null;
      return (conf ? confChip(conf)
                   : `<span class="tag unver-tag">Not confirmed</span>`) + audit;
    }
    if (!willWrite) return "";   // status column carries the one chip
    if (s.confidence) return confChip(s.confidence);
    const src = Array.isArray(s.source) ? s.source : [];
    if (src.length) return provChipHtml(src[0]);
    return `<span class="tag unver-tag">Not confirmed</span>`;
  }
  // manual-step presence + selection (a whole pair/macro toggles as one)
  function manualStepPresent(e) {
    const s = e.src || {};
    if ((e.srcKind || e.kind) === "direct")
      return directStepPresent({rows: (s.rows || []).map(r => r),
                                delta: 1 << (s.delta_bit || 0)});
    return iffStepPresent({rows: [e.row], words: [e.word]});
  }
  function manualSelected(e) {
    const k = "k:" + e.key;
    if (k in planSel) return planSel[k];
    if (e.optIn) return false;         // opt-in groups default OFF (221b)
    return !manualStepPresent(e);      // default ON unless already burned
  }
  function setManualSelected(e, on) { planSel["k:" + e.key] = on; renderQueue(); }
  // per-RECORD queueable list in master burn order, deduplicated: FF words
  // once; direct/IFF/retarget rows fixed (one record per row, kind carried).
  function masterPlanEntries() {
    const out = [], seen = new Set();
    for (const g of masterGroups()) for (const e of g.entries) {
      if (e.srcKind === "direct") {
        for (const rw of e.rows) {
          const k = e.kind + rw.row + ":" + rw.word;
          if (!seen.has(k)) { seen.add(k);
            out.push({kind: e.kind, key: e.key, optIn: e.optIn, src: e.src,
                      srcKind: e.srcKind, word: rw.word, row: rw.row}); }
        }
      } else if (e.row === undefined) {
        if (!seen.has(e.word)) { seen.add(e.word); out.push(e); }
      } else {
        const k = e.kind + e.row + ":" + e.word;
        if (!seen.has(k)) { seen.add(k);
          out.push({kind: e.kind, key: e.key, optIn: e.optIn, src: e.src,
                    srcKind: e.srcKind, word: e.word, row: e.row}); }
      }
    }
    return out;
  }
  function entrySelected(e) {
    return e.row === undefined ? planWordSelected(e.word) : manualSelected(e);
  }
  function entryQueueKey(e) {
    return e.row === undefined ? "w" + (e.word >>> 0)
                               : "r" + e.row + "w" + (e.word >>> 0);
  }
  // --- device ID records (chain 2, blocks 37/38). A queue may hold ONE pair.
  const chBlk = w => (w & 31) + ":" + ((w >>> 6) & 1023);
  const isIdWord = w => ["2:37", "2:38"].includes(chBlk(w));
  const isFFq = q => !q.kind || q.kind === "ff";
  function customIdQueued() {
    // an ID the owner typed, as opposed to the plan's own A100 pair
    return burnQueue.find(q => isFFq(q) && isIdWord(q.word) &&
      q.src !== "master plan" && q.src !== "feature picker" &&
      !IDENTITY_WORDS.includes(q.word >>> 0)) || null;
  }
  function dropIdRecords() {
    let n = 0;
    for (let i = burnQueue.length - 1; i >= 0; i--)
      if (isFFq(burnQueue[i]) && isIdWord(burnQueue[i].word)) { burnQueue.splice(i, 1); n++; }
    return n;
  }
  // Keys of everything already queued. A fuse record counts as queued by its
  // WORD, whatever row it was given, and the plan's A100 ID counts as handled
  // while the owner's own ID is queued. Two option bits on one row share one
  // queue entry (ECC and OpenGL on rows 6/7), so a direct record counts as
  // queued when the queued word for its row contains it.
  function queuedKeys() {
    const keys = new Set(burnQueue.map(q =>
      (q.customRow === undefined || q.customRow === null)
        ? "w" + (q.word >>> 0) : "r" + q.customRow + "w" + (q.word >>> 0)));
    for (const q of burnQueue) if (isFFq(q)) keys.add("w" + (q.word >>> 0));
    if (customIdQueued()) for (const e of masterPlanEntries())
      if (e.row === undefined && isIdWord(e.word)) keys.add(entryQueueKey(e));
    const direct = burnQueue.filter(q => q.kind === "direct");
    if (direct.length) for (const e of masterPlanEntries())
      if (e.srcKind === "direct" && direct.some(q => q.customRow === e.row &&
          ((q.word & e.word) >>> 0) === (e.word >>> 0))) keys.add(entryQueueKey(e));
    return keys;
  }
  function masterEntries() {     // allocator input: queue + selected unqueued plan records, in order
    const mirror = document.getElementById("gb-mirror").checked;
    const entries = burnQueue.map(q => ({word: q.word, mirror: !!q.mirror, customRow: q.customRow}));
    const queued = queuedKeys();
    for (const e of masterPlanEntries()) {
      if (!entrySelected(e) || queued.has(entryQueueKey(e))) continue;
      entries.push(e.row === undefined ? {word: e.word, mirror}
                                       : {word: e.word, mirror: false,
                                          customRow: e.row, kind: e.kind});
    }
    return {entries, queued};
  }
  // manual-path presence: DIRECT rows by delta-bit containment, IFF rows by
  // word containment in the dump — a manual step whose bits are NOT yet in
  // this card's dump is PROPOSED (the plan wants it; it is not burned yet),
  // exactly like the queueable FF words; already-set steps show ALREADY
  // PRESENT and need no action.
  function iffStepPresent(s) {
    const rows = D.rows || {};
    return s.rows.every((r, i) => {
      const v = rows[String(r)];
      return typeof v === "number" && ((v & s.words[i]) >>> 0) === (s.words[i] >>> 0);
    });
  }
  function renderPlan() {
    const el = document.getElementById("plan-rows");
    if (!el) return;
    if (!D.shadow) { uiPaint("gb-plan", el, `<span class="note">load a dump first</span>`); return; }
    // task 221b: the plan IS the server's payload — fail-closed states first.
    if (MASTER_PLAN === null) {
      uiPaint("gb-plan", el, `<span class="note">loading master plan from the server registry (GET /api/master_plan)…</span>`);
      return;
    }
    // task 231 FIX1: transient lock contention is NEVER a refusal. While
    // the card is held by another operation the face is AMBER waiting —
    // auto-retry every 4 s (cap 5 min, then a Retry button). Substantive
    // refusals (driver bound, planner Refusal) keep the red face below.
    // HARD RULE: while waiting we never fall back to any saved-dump source.
    if (MASTER_PLAN.__waiting) {
      const capped = planWaitCapped();
      uiPaint("gb-plan", el,
        `<div class="verdict warnv" style="border-left:3px solid var(--warn);padding:6px 10px">` +
        `<b class="warn">The card is busy with another operation — waiting; nothing has changed.</b>` +
        `<div class="note" id="plan-wait-note">${esc(MASTER_PLAN.__waiting)}` +
        (capped
          ? ` — automatic waiting stopped after 5 min. <button class="btn" id="plan-wait-retry" type="button">Retry</button>`
          : ` — retrying automatically every 4 s.`) +
        `</div></div>`);
      const rb = document.getElementById("plan-wait-retry");
      if (rb) rb.onclick = () => { PLAN_WAIT_T0 = Date.now(); loadMasterPlan(); };
      return;
    }
    if (MASTER_PLAN.__error) {
      // task 226 F3: the plan face renders HUMAN reasons only — the
      // shared mapper scrubs any raw exception line (the 225-F3
      // "BlockingIOError [Errno 11]" leak class) before it reaches the
      // user; planner refusals pass through verbatim (already prose).
      uiPaint("gb-plan", el, `<b class="bad">master plan refused</b> — ` +
        `<span class="note">${esc(planErrText(MASTER_PLAN.__error))}</span>`);
      return;
    }
    const mp = MASTER_PLAN;
    const groups = masterGroups();
    const {entries, queued} = masterEntries();
    const asg = assignRows(entries);
    const hex = w => "0x" + (w >>> 0).toString(16).toUpperCase().padStart(8, "0");
    const hex16 = v => "0x" + (v & 0xFFFF).toString(16).toUpperCase().padStart(4, "0");
    // ONE global allocation: walk plan records in master order and consume
    // the allocator rows in exactly the order masterEntries added them.
    const plan = masterPlanEntries();
    // queue key -> burnQueue index: the allocator's FIRST rows belong to the
    // queue in order, so a queued plan record can show its real assigned row.
    const qIdx = {};
    burnQueue.forEach((q, i) => {
      qIdx[(q.customRow === undefined || q.customRow === null)
        ? "w" + (q.word >>> 0) : "r" + q.customRow + "w" + (q.word >>> 0)] = i;
      if (isFFq(q)) qIdx["w" + (q.word >>> 0)] = i;
    });
    const qRow = k => (asg && qIdx[k] !== undefined && asg.rows[qIdx[k]])
      ? asg.rows[qIdx[k]].row : null;
    const rowOf = {}; let ai = burnQueue.length, noFree = 0, selN = 0, presN = 0, tot = 0;
    let manualSel = 0, manualTot = 0, qN = 0;
    const rowsTaken = [];
    for (const e of plan) {
      if (e.row === undefined) {
        tot++;
        const st = lastWinsStatus(e.word);
        if (st && st.state === "present") presN++;
        if (!entrySelected(e)) continue;
        selN++;
        if (queued.has(entryQueueKey(e))) { qN++; continue; }
        rowOf[e.word] = asg ? asg.rows[ai++] : undefined;
        if (rowOf[e.word]) rowsTaken.push(rowOf[e.word].row);
        else if (asg) noFree++;
      } else {
        manualTot++;
        if (!entrySelected(e)) continue;
        manualSel++;
        if (queued.has(entryQueueKey(e))) { qN++; continue; }
        if (asg) ai++;          // customRow entry: allocator slot consumed, row fixed
        rowsTaken.push(e.row);
      }
    }
    let ph = "";
    // task 222: persistent amber source strip — the plan face names its
    // source whenever it is a saved-dump review, and states the gate.
    if (mp.source === "saved-dump") {
      const dp = mp.dump || {};
      // task 231 FIX2: the loud source banner — names the dump DIR and its
      // own capture ts, states plainly it is not the live card, and offers
      // the one-click way back. Honest-only: no freshness claims beyond
      // what the server payload actually carries.
      ph += `<div class="card verdict warnv" id="plan-dump-src" style="margin-bottom:8px">` +
        `<b class="warn">PLAN OF SAVED DUMP ${esc(String(dp.serial || "?"))}/` +
        `${esc(String(dp.started || "?"))}</b> — arming/burning is disabled ` +
        `while browsing; press Back to current first` +
        `<div><b class="warn">Viewing saved dump ${esc(String(dp.dir || (HIST && HIST.dir) || "?"))} ` +
        `captured ${esc(String(dp.captured || dp.started || "?"))} — not your live card.</b> ` +
        `<button class="btn" id="plan-dump-back" type="button">← Back to live card</button></div></div>`;
    }
    // top-level planner refusals ride the payload — never dropped (fail-closed)
    for (const r of (mp.refusals || []))
      ph += `<div class="note" style="margin-bottom:8px"><b class="bad">planner refusal</b> — ${esc(String(r))}</div>`;
    ph += `<table class="pbtable mptable"><colgroup><col class="c-tick"><col class="c-row">` +
      `<col><col class="c-chg"><col class="c-conf"><col class="c-stat"></colgroup>` +
      `<thead><tr><th></th><th>Row</th><th>What it changes</th><th>Value</th>` +
      `<th>Confidence</th><th>Status</th></tr></thead><tbody>`;
    const TAG = {
      ready: t => `<span class="tag ready-tag" title="${esc(t)}">Ready to burn</span>`,
      queued: () => `<span class="tag queued-tag">Queued</span>`,
      set: t => `<span class="tag set-tag" title="${esc(t)}">Already set on this card</span>`,
      off: () => `<span class="note">Not selected</span>`};
    const vals = (now, after) => now === after
      ? `<div class="mpval mono"><span>stays</span>${after}</div>`
      : `<div class="mpval mono"><span>now</span>${now}</div><div class="mpval mono"><span>after</span>${after}</div>`;
    const qBtn = (inQ, attr, v) => inQ
      ? `<button class="btn" data-plan-unqueue${attr}="${esc(String(v))}" title="take this out of the burn queue">Remove</button>`
      : `<button class="btn" data-plan-add${attr}="${esc(String(v))}" title="add this to the burn queue">Queue</button>`;
    for (const sec of masterSections(groups)) {
      const isOn = e => e.srcKind === "iff_patch" ? !!groupSel[(e.gid)]
        : e.srcKind === "ff" ? planWordSelected(e.word) : manualSelected(e);
      sec.items.forEach(x => { x.e.gid = x.g.id; });
      const nOn = sec.items.filter(x => isOn(x.e)).length;
      ph += `<tr class="mpsec" data-mpsec="${sec.id}"><td colspan="6"><b>${esc(sec.title)}</b>` +
        `<span>${sec.items.length ? `${nOn} of ${sec.items.length} selected` : "nothing to burn here"}</span></td></tr>`;
      for (const g of sec.notes)
        ph += `<tr class="mpnote"><td colspan="6"><b>${esc(g.title)}</b>${masterGroupState(g)}</td></tr>`;
      let lastPair = "";
      for (const {g, e} of sec.items) {
        const s = e.src || {}, on = isOn(e);
        let tick, row, field, value, badge, stat, inQ;
        if (e.srcKind === "ff") {
          const w = e.word, st = lastWinsStatus(w);
          const present = !!(st && st.state === "present");
          inQ = queued.has(entryQueueKey(e));
          const own = isIdWord(w) ? customIdQueued() : null;
          const a = on && !inQ ? rowOf[w] : null;
          tick = `<input type="checkbox" class="psel" data-sel-word="${w}"${on ? " checked" : ""} aria-label="select ${esc(featNames(s.feature))}">`;
          row = own ? `<span class="note">not used</span>`
            : inQ ? `<b>${qRow("w" + (w >>> 0)) ?? "row ?"}</b>`
            : !on ? `<span class="note">next free</span>`
            : !asg ? `<span class="note">rows pending</span>`
            : a === null || a === undefined ? `<b class="bad">NO FREE ROW</b>`
            : `<b data-planrow="${a.row}${a.mirror ? "+" + (a.row + 1) : ""}">${a.row}${a.mirror ? ` + ${a.row + 1}` : ""}</b>`;
          field = `chain ${s.chain} · block ${s.block} · <span class="mono">${hex(w)}</span>`;
          value = vals(hex16(s.before), hex16(s.after));
          badge = masterBadges(s, !present);
          stat = own ? `<span class="tag over-tag">Your ID 0x${ffEffect(own.word).devid.toString(16).toUpperCase()} burns instead</span>`
            : (inQ ? TAG.queued() : present ? TAG.set("state: present, row " + st.row)
              : on ? TAG.ready("state: proposed") : TAG.off()) + qBtn(inQ, "", w) +
            (st && st.state === "superseded"
              ? `<span class="tag over-tag" title="state: superseded">Overridden at row ${st.byRow}</span>` : ``);
        } else if (e.srcKind === "direct") {
          const present = manualStepPresent(e);
          inQ = e.rows.every(rw => queued.has("r" + rw.row + "w" + rw.word));
          tick = `<input type="checkbox" class="psel" data-sel-key="${esc(e.key)}"${on ? " checked" : ""} aria-label="select ${esc(featNames(s.feature))}">`;
          row = `<b>${e.rows.map(rw => rw.row).join(" + ")}</b>`;
          field = `option bit ${esc(s.field || "")}` +
            (e.optIn ? `<br>${esc(GCOPY[s.feature] || "")}` : ``);
          const vs = e.rows.map(rw => vals(hex((D.rows || {})[String(rw.row)] || 0), hex(rw.word)));
          value = vs.every(v => v === vs[0]) ? vs[0]
            : vs.map((v, i) => `<div class="mpfield">row ${e.rows[i].row}</div>` + v).join("");
          badge = masterBadges(s, !present);
          stat = (inQ ? TAG.queued() : present ? TAG.set("state: present")
              : on ? TAG.ready("state: proposed") : TAG.off()) +
            (present && !inQ ? "" : qBtn(inQ, "-key", e.key));
        } else {
          const patch = e.srcKind === "iff_patch";
          const present = manualStepPresent(e);
          inQ = queued.has("r" + e.row + "w" + (e.word >>> 0));
          // the optional pair has ONE tick: it queues or removes both rows
          tick = patch
            ? (lastPair === g.id ? `` : `<input type="checkbox" data-sel-group="${esc(g.id)}"${on ? " checked" : ""}${g.blocked ? " disabled" : ""} aria-label="select ${esc(featNames(s.feature))}">`)
            : `<input type="checkbox" class="psel" data-sel-key="${esc(e.key)}"${on ? " checked" : ""} aria-label="select ${esc(featNames(s.feature))}">`;
          if (patch) lastPair = g.id;
          row = `<b>${e.row}</b>`;
          field = `<span title="pre-firmware register write at boot · burns LAST">` +
            `${patch ? "existing boot instruction, rewritten" : "boot instruction"}</span> · ` +
            `<span class="mono">0x${(s.address >>> 0).toString(16).toUpperCase()}</span> ${/header/i.test(s.role || "") ? "address" : "value"}`;
          value = vals(hex(patch ? s.before : ((D.rows || {})[String(e.row)] || 0)), hex(e.word));
          badge = masterBadges(s, !present);
          stat = (inQ ? TAG.queued() : present
              ? (patch ? `<span class="tag set-tag" title="state: retargeted">Already done on this card</span>` : TAG.set("state: present"))
              : on ? TAG.ready("state: proposed") : TAG.off()) +
            (patch || (present && !inQ) ? "" : qBtn(inQ, "-key", e.key));
        }
        ph += `<tr class="pbrow mprow${on || inQ ? "" : " pboff"}${inQ ? " pbqueued" : ""}">` +
          `<td>${tick}</td><td>${row}</td>` +
          `<td>${esc(featNames(s.feature) || "—")}<div class="mpfield">${field}</div></td>` +
          `<td>${value}</td><td>${badge}</td><td><div class="mpstat">${stat}</div></td></tr>`;
      }
    }
    ph += `</tbody></table>`;
    uiPaint("gb-plan", el, ph);
    // task 231 FIX2: the banner's one-click return (same single exit as
    // the sticky histbar — backToCurrent, never a private half-exit).
    const pdb = document.getElementById("plan-dump-back");
    if (pdb) pdb.onclick = () => backToCurrent();
    // summary AFTER the table loop: counts are complete only then
    const sum = document.getElementById("plan-summary");
    uiPaint("plan-summary", sum, tot
      ? `<b>${selN + manualSel} of ${tot + manualTot} rows selected</b>` +
        (qN ? ` · ${qN} queued` : "") +
        (presN ? ` · ${presN} already set` : "") +
        (rowsTaken.length ? ` · rows ${Math.min(...rowsTaken)}–${Math.max(...rowsTaken)}` : "") +
        (noFree ? ` · <b class="bad">${noFree} NO FREE ROW</b>` : "")
      : `<span class="note">no queueable words</span>`);
    el.querySelectorAll("[data-sel-word]").forEach(c => c.onchange = () => {
      setPlanWordSelected(+c.dataset.selWord, c.checked);
    });
    el.querySelectorAll("[data-sel-key]").forEach(c => c.onchange = () => {
      const e = masterPlanEntries().find(x => x.key === c.dataset.selKey);
      if (e) setManualSelected(e, c.checked);
    });
    // task 221b: the opt-in group tick — ticking queues BOTH pair rows
    // through the SAME queueAdd path (server guards remain the authority);
    // un-ticking removes exactly those rows from the queue.
    el.querySelectorAll("[data-sel-group]").forEach(c => c.onchange = () => {
      const gid = c.dataset.selGroup;
      const g = masterGroups().find(x => x.id === gid);
      if (!g) return;
      groupSel[gid] = c.checked;
      const fixed = g.entries.filter(e => e.row !== undefined);
      if (c.checked) {
        let n = 0;
        for (const e of fixed) { queueAdd(e.word, "master plan", e.row, false, e.kind); n++; }
        if (n) note(`opt-in group "${gid}" queued ${n} record(s) — the server guards remain the authority`, "warnl");
      } else {
        const keys = new Set(fixed.map(e => "r" + e.row + "w" + (e.word >>> 0)));
        let n = 0;
        for (let i = burnQueue.length - 1; i >= 0; i--) {
          const q = burnQueue[i];
          const qk = (q.customRow === undefined || q.customRow === null)
            ? "w" + (q.word >>> 0) : "r" + q.customRow + "w" + (q.word >>> 0);
          if (keys.has(qk)) { burnQueue.splice(i, 1); n++; }
        }
        if (n) { checkFp = null; G.armRes = null; note(`${n} record(s) removed from the queue — opt-in group "${gid}"`, "warnl"); }
      }
      renderQueue();
    });
    el.querySelectorAll("[data-plan-add]").forEach(b => b.onclick = () => {
      queueAdd(+b.dataset.planAdd, "master plan");
    });
    el.querySelectorAll("[data-plan-add-key]").forEach(b => b.onclick = () => {
      // one click queues the WHOLE pair/macro (every row of the step)
      for (const e of masterPlanEntries())
        if (e.key === b.dataset.planAddKey)
          queueAdd(e.word, "master plan", e.row, false, e.kind);
    });
    el.querySelectorAll("[data-plan-unqueue]").forEach(b => b.onclick = () => {
      const w = (+b.dataset.planUnqueue) >>> 0;
      let n = 0;
      for (let i = burnQueue.length - 1; i >= 0; i--)
        if (isFFq(burnQueue[i]) && (burnQueue[i].word >>> 0) === w) { burnQueue.splice(i, 1); n++; }
      if (n) { checkFp = null; G.armRes = null; note(`record removed from the queue — plan rows re-assigned`, "warnl"); }
      renderQueue();
    });
    el.querySelectorAll("[data-plan-unqueue-key]").forEach(b => b.onclick = () => {
      // removes the WHOLE pair/macro the button belongs to
      const recs = masterPlanEntries().filter(x => x.key === b.dataset.planUnqueueKey);
      const keys = new Set(recs.map(entryQueueKey));
      let n = 0;
      // a merged option-bit row loses only this record's bit
      for (const e of recs) if (e.srcKind === "direct") {
        const bit = 1 << (e.src.delta_bit || 0);
        for (const q of burnQueue)
          if (q.kind === "direct" && q.src === "master plan" && q.customRow === e.row &&
              (q.word >>> 0) !== (e.word >>> 0) && (q.word & bit)) {
            q.word = (q.word & ~bit) >>> 0; n++;
          }
      }
      for (let i = burnQueue.length - 1; i >= 0; i--) {
        const q = burnQueue[i];
        const qk = (q.customRow === undefined || q.customRow === null)
          ? "w" + (q.word >>> 0) : "r" + q.customRow + "w" + (q.word >>> 0);
        if (keys.has(qk)) { burnQueue.splice(i, 1); n++; }
      }
      if (n) { checkFp = null; G.armRes = null; note(`${n} record(s) removed from the queue`, "warnl"); }
      renderQueue();
    });
  }
  function queueAdd(word, src, customRow, mirror, kind) {
    // one word, one row — a duplicate word would burn a second blank row
    // with the same value and steal it from the correction budget.
    const hasRow = customRow !== undefined && customRow !== null;
    if (burnQueue.some(q => hasRow
        ? q.customRow === customRow && (q.word >>> 0) === (word >>> 0)
        : (q.customRow === undefined || q.customRow === null) &&
          (q.word >>> 0) === (word >>> 0))) {
      note(`word 0x${(word >>> 0).toString(16).toUpperCase()} is already in the queue — one word, one row`, "warnl");
      return;
    }
    // One fuse setting, one record. Simple and Advanced plan the same card, so
    // the newer plan replaces the other one's record instead of adding a
    // second; an ID the owner typed stays unless Simple is asked for the A100.
    if (!kind || kind === "ff") {
      if (src === "master plan") {
        if (isIdWord(word) && customIdQueued()) {
          note("your own device ID is queued, so the A100 ID was left out", "warnl"); return; }
        if (burnQueue.some(q => isFFq(q) && (q.word >>> 0) === (word >>> 0))) {
          note("that record is already in the queue", "warnl"); return; }
      }
      for (let i = burnQueue.length - 1; i >= 0; i--) {
        const q = burnQueue[i];
        if (!isFFq(q) || chBlk(q.word) !== chBlk(word)) continue;
        if ((src === "master plan" && q.src === "feature picker") ||
            (src === "feature picker" && (q.src === "master plan" || isIdWord(word) ||
                                          (q.word >>> 0) === (word >>> 0)))) burnQueue.splice(i, 1);
      }
    }
    // two option bits on one row are ONE write: merge plan records, never a
    // hand-typed or Simple-mode entry (those still clash and are refused)
    const same = kind === "direct" && src === "master plan"
      ? burnQueue.find(q => q.kind === "direct" && q.src === src && q.customRow === customRow) : null;
    if (same) same.word = (same.word | word) >>> 0;
    else burnQueue.push({ word, src, customRow, mirror: !!mirror, kind: kind || "ff" });
    normalizeQueue();
    checkFp = null; G.armRes = null;
    renderQueue();
  }
  const BURN_ORDER_CHAIN1 = [11, 12, 13, 14, 15, 16, 17, 24, 25, 26, 27, 28, 8, 5, 6, 7, 20, 21, 19];
  function burnRank(word) {
    // mirrors ga100_ff.burn_rank: parts before the group that holds them, A100 ID last
    const w = word >>> 0;
    const chain = w & 31, block = (w >>> 6) & 1023;
    if (chain === 1 && BURN_ORDER_CHAIN1.indexOf(block) !== -1) {
      return [0, BURN_ORDER_CHAIN1.indexOf(block), 0];
    }
    if (chain === 2 && (block === 37 || block === 38)) {
      return [2, chain, block];
    }
    return [1, chain, block];
  }
  function normalizeQueue() {
    // server burn-order invariant: direct rows first, FF in burn order, IFF
    // LAST (IFF_RECORD.start moves — every FF record must sit below it).
    // Re-queueing an FF word after the plan's IFF macros (e.g. DEVID)
    // must not lock the check; stable sort keeps routing order (6/7 →
    // 48/49 → 2/3) and macro order intact inside each class.
    const rank = q => q.kind === "direct" ? 0 : q.kind === "iff" ? 2 : 1;
    burnQueue.sort((a, b) => {
      const ra = rank(a), rb = rank(b);
      if (ra !== rb) return ra - rb;
      if (ra === 1) {
        const ka = burnRank(a.word), kb = burnRank(b.word);
        return (ka[0] - kb[0]) || (ka[1] - kb[1]) || (ka[2] - kb[2]);
      }
      return 0;
    });
  }
  // A queue restored from localStorage may predate this normalizer (saved
  // by an older console, or by a tab that crashed mid-edit) — normalize it
  // ONCE at startup so the first Check queue payload is already in server
  // burn order. Stable sort: a queue that is already ordered is untouched.
  normalizeQueue();
  function renderQueue() {
    try { localStorage.setItem("ga100.burnQueue",
                               JSON.stringify(burnQueue)); } catch (e) {}
    // task 30: proposed rows (suggested card) are computed over the
    // CURRENT queue — keep them in step with every queue change.
    // task 35c: the INTENDED-state panel too (its rows now offset the queue).
    renderPlan(); renderProposedBurns();
    const el = document.getElementById("queue-rows");
    if (!burnQueue.length) { uiPaint("queue-rows", el, `<span class="note">queue empty — add suggested or custom records</span>`); updateQueueCard(); return; }
    // task 27: show each entry's assigned row through the SAME allocator the
    // burn payload uses — what the queue displays IS what it will burn.
    const asg = assignRows(burnQueue);
    // task 35e: same table shape as the proposed-burns panel.
    uiPaint("queue-rows", el, `<table class="pbtable"><thead><tr><th>#</th><th>Word</th>` +
      `<th>Target row</th><th>Field</th><th>Status</th><th>Via</th><th></th></tr></thead><tbody>` +
      burnQueue.map((q, i) => {
        const isFF = !q.kind || q.kind === "ff";
        const f = ffEffect(q.word);
        const st = isFF ? lastWinsStatus(q.word) : null;
        const a = asg ? asg.rows[i] : null;
        const rowCell = asg ? (a !== null
            ? `<span class="mono" data-qrow="${a.row}${a.mirror ? "+" + (a.row + 1) : ""}">row ${a.row}${a.mirror ? ` + mirror ${a.row + 1}` : ""}</span>`
            : `<b class="bad">NO FREE ROW (block ${ffDecode(q.word).blk})</b>`) : "";
        const statusCell = st && st.state === "present"
            ? `<span class="tag set-tag">⚠ already present — likely no-op (row ${st.row})</span>`
            : st && st.state === "superseded"
              ? `<span class="tag over-tag">SUPERSEDED at row ${st.byRow}</span>`
              : `<span class="note">—</span>`;
        // task 67 (UX66 F4): while/after a burn campaign the Status column
        // shows the SERVER's per-record result (stats.burned) — the table
        // the operator queued from IS the results table.
        const res = a ? burnResultFor(a) : null;
        // task 67 (UX66 F5-lite): Check-queue preview verdict, bound to the
        // exact (row, word) — a re-allocation drops the stale verdict.
        const vd = a ? queueVerdicts[a.row + ":" + q.word] : null;
        const vdCell = vd
          ? `<br><span class="tag ${vd === "SAFE TO BURN" ? "ok-tag" : "prop-tag"}" title="Check queue preview: ${esc(vd)}">preview: ${esc(vd)}</span>`
          : "";
        return `<tr class="pbrow${st && st.state === "present" ? " qwarn" : ""}">` +
          `<td class="mono">#${i + 1}</td>` +
          `<td class="mono">${isFF ? "" : `<span class="tag">${q.kind.toUpperCase()}</span> `}0x${q.word.toString(16).toUpperCase().padStart(8, "0")}</td>` +
          `<td>${rowCell}</td>` +
          `<td class="note">${isFF
              ? esc(f.key) + (f.field === "DEVID" ? ` → 0x${f.devid.toString(16).toUpperCase()}` : "") +
                (ffDecode(q.word).ch && !ffDecode(q.word).iff
                  ? `<br><span class="note">two-step: inert → arm</span>` : "")
              : `<b>${q.kind}</b> · fixed row · one write`}</td>` +
          `<td>${(res ? burnResultTag(res) : statusCell) + vdCell}</td>` +
          `<td class="note">${esc(q.src)}</td>` +
          `<td><button class="btn" data-q-del="${i}">✕</button></td></tr>`;
      }).join("") + `</tbody></table>`);
    // verdicts bind to (row, word): prune entries the queue no longer holds
    const live = new Set();
    if (asg) asg.rows.forEach((a, i) => { if (a) live.add(a.row + ":" + burnQueue[i].word); });
    Object.keys(queueVerdicts).forEach(k => { if (!live.has(k)) delete queueVerdicts[k]; });
    el.querySelectorAll("[data-q-del]").forEach(b => b.onclick = () => {
      burnQueue.splice(+b.dataset.qDel, 1); checkFp = null; G.armRes = null; renderQueue(); });
    updateQueueCard();
  }
  // task 67 (UX66 F4): map the assigned row (or its mirror) to the burn
  // result reported by /api/glitch/status stats.burned.
  function burnResultFor(a) {
    if (!burnResults || a === null) return null;
    const r = burnResults[a.row] !== undefined ? burnResults[a.row]
              : (a.mirror ? burnResults[a.row + 1] : undefined);
    if (r !== undefined && r !== null) return r.result;
    return burnPending ? "pending" : null;
  }
  function burnResultTag(res) {
    if (res === "pending") return `<span class="note">pending</span>`;
    if (res === "VERIFY OK") return `<span class="tag ok-tag">VERIFY OK</span>`;
    if (res === "ALREADY BURNED") return `<span class="tag prop-tag">ALREADY BURNED</span>`;
    return `<b class="bad">${esc(String(res))}</b>`;   // ABORT … / VERIFY FAIL / …
  }
  // Owner rule (2026-12-01, supersedes 2026-11-30): a record leaves the
  // queue the moment the server reports VERIFY OK / ALREADY BURNED for its
  // EXACT (row, value) — live, while the campaign still runs. VERIFY OK is
  // the post-write readback verification, so it needs no dump re-confirm;
  // the value binding means a re-allocated row can never prune a record
  // on another word's stale result. After the campaign the old dump-
  // presence pass still runs for results written by older servers (no
  // value field). Aborted/failed records STAY: fail-stop means the queue
  // is invalid and the operator must see exactly what was attempted.
  function pruneBurnedQueue(j) {
    if (!burnQueue.length) return;
    const ok = r => r === "VERIFY OK" || r === "ALREADY BURNED";
    const okAt = (row, word) => {
      const b = burnResults && burnResults[row];
      return !!b && ok(b.result) &&
        (b.value === undefined || (b.value >>> 0) === (word >>> 0));
    };
    const asg = assignRows(burnQueue);
    if (!asg) return;
    // present: the word already sits in the live dump — burned by this or
    // any earlier campaign. This is the reload/reboot backstop: a server
    // restart wipes stats.burned, so result-binding alone would strand
    // finished records forever (owner rule: a finished burn leaves the
    // queue EMPTY).
    const present = (q, a) => {
      if (q.kind && q.kind !== "ff") {
        const row = a && a.row !== undefined ? a.row : q.row;
        return ((D.rows || {})[String(row)] >>> 0) === (q.word >>> 0);
      }
      const st = lastWinsStatus(q.word);
      return !!(st && st.state === "present");
    };
    const drop = [];
    const inHist = (q, a) => {
      if (q.kind && q.kind !== "ff") {
        const row = a && a.row !== undefined ? a.row : q.row;
        return histRows.has(row + ":" + (q.word >>> 0));
      }
      // FF words are block-scoped: the same word verified on ANY row has
      // the same last-wins effect — it needs no second burn.
      return histWords.has(q.word >>> 0);
    };
    burnQueue.forEach((q, i) => {
      const a = asg.rows[i];
      if (j.running) {
        // live: the server's VERIFY OK readback is the verification
        if (a && okAt(a.row, q.word) && (!a.mirror || okAt(a.row + 1, q.word)))
          drop.push(i);
        return;
      }
      if (a && okAt(a.row, q.word) && (!a.mirror || okAt(a.row + 1, q.word)))
        { drop.push(i); return; }
      if (inHist(q, a)) { drop.push(i); return; }   // journal-verified burn
      if (present(q, a)) drop.push(i);              // burned outside this console
    });
    if (!drop.length) return;
    for (let i = drop.length - 1; i >= 0; i--) burnQueue.splice(drop[i], 1);
    checkFp = null; G.armRes = null;                        // queue changed — re-check before next burn
    renderQueue();
  }
  // ---- shared free-row assignment (task 27, single source) ----
  // The layout rows are assigned against: the live card's FF layout when
  // present, else the SHOWN dump's own ff_layout (embedded by dumps_get
  // with the same zone math server-side) — so proposals name exact rows
  // even while browsing saved dumps with no card.
  function burnLayout() {
    // task 222: while browsing, the SHOWN dump's own layout is the
    // geometry — the live card's burn zone must never size a saved
    // dump's plan rows (budget vs live layout was the same-class skew).
    if (HIST && D && D.ff_layout && D.ff_layout.burn_zone) return D.ff_layout;
    if (ffLayout && ffLayout.burn_zone) return ffLayout;
    const L = (D && D.ff_layout) || null;
    return L && L.burn_zone ? L : null;
  }
  // Assign free rows to entries in QUEUE ORDER using PER-RECORD last-wins
  // placement (task 31, chain-keyed per rev-123 B3): the controller
  // replays FF records in row order and the LAST record per (chain, block)
  // wins (ga100_ff.decode), so a word for chain C block B lands at the
  // first blank row strictly after the last row holding a record for THAT
  // (chain, block) (L.last_row_for_record, server-computed, keys
  // 'ch<chain>b<block>'); a record with no history
  // starts at ff_start. Rows already taken earlier in the same batch are
  // skipped, mirror pairs keep even-alignment. No global burn-zone bound:
  // the buffer-after-last-occupied heuristic collapsed the burn zone on
  // already-burned cards whose records scatter to the end of the region.
  // queueRecords(), the queue display, the INTENDED-state proposal panel
  // and the Advanced card all go through this one function, so proposed
  // rows == queued rows by construction. Returns
  // {rows: [{row, mirror}|null], exhaustedAt, noFree} — rows[i] is null
  // only for the word whose own block has no free row (exhaustedAt is the
  // first such index, noFree their count; other words still get rows) —
  // or null when no layout is known. The server re-validates every row
  // against ff_policy at burn time; this only picks plausible candidates
  // so the common case needs no manual row typing.
  function assignRows(entries) {
    const L = burnLayout();
    if (!L) return null;
    // Occupancy is judged by VALUE, not key presence: real dumps contain
    // every row key 0..487, blanks included, with value 0x0/0xFFFFFFFF
    // (same blank rule as the row table and the server's ff_layout_from_rows).
    const dumpRows = D.rows || {};
    const used = new Set(Object.keys(dumpRows).map(Number).filter(r => {
      const v = dumpRows[r];
      return typeof v === "number" && v !== 0 && v !== 0xFFFFFFFF;
    }));
    // task 35c: explicitly typed rows are reserved BEFORE auto-allocation —
    // two burns must never share a row (fuses only OR; a second record on
    // an occupied row corrupts the first). A custom row that collides with
    // the dump or with another custom row is reported, not silently shared.
    // customClash = both kinds together; occupiedClash (the card read shows
    // data there) and dupClash (two queue entries name the row) let the
    // refusal say which one it is.
    const customClash = [], occupiedClash = [], dupClash = [];
    const inDump = new Set(used), named = new Set();
    for (const q of entries) if (q.customRow) {
      const r = +q.customRow;
      // direct/IFF kinds DELTA-write onto known occupied rows (PLM pairs)
      // or fixed macro slots — occupancy is the point, not a clash.
      if (q.kind !== "direct" && q.kind !== "iff" && used.has(r)) {
        customClash.push(r);
        (named.has(r) && !inDump.has(r) ? dupClash : occupiedClash).push(r);
      }
      used.add(r); named.add(r);
      if (q.mirror) { used.add(r + 1); named.add(r + 1); }
    }
    const recLast = {};
    const raw = L.last_row_for_record || {};
    Object.keys(raw).forEach(k => { recLast[k] = raw[k]; });
    const cur = {};   // 'ch<ch>b<blk>' -> next candidate row (advances past rows this batch took)
    const alloc = (word, mirror) => {
      const ffd = ffDecode(word);
      const key = "ch" + ffd.ch + "b" + ffd.blk;
      let c = cur[key] !== undefined ? cur[key]
        : Math.max(L.ff_start, (recLast[key] !== undefined ? recLast[key] : L.ff_start - 1) + 1);
      if (mirror && (c & 1)) {
        // Keep mirror pairs even-aligned: an odd row is consumed as padding.
        // When the odd row is already used (the previous pair's mirror
        // partner) just advance — the while loop below skips the rest.
        used.add(c);
        c++;
      }
      while (used.has(c) && c <= (L.ff_dec_end || L.ff_end)) c++;
      if (c > (L.ff_dec_end || L.ff_end)) { cur[key] = c; return null; }
      used.add(c);
      cur[key] = c + 1;
      if (mirror) { used.add(c + 1); cur[key] = c + 2; }
      return c;
    };
    const rows = [];
    let exhaustedAt = -1, noFree = 0;
    entries.forEach((q, i) => {
      const row = q.customRow || alloc(q.word, !!q.mirror);
      if (row === null || row === undefined) {
        if (exhaustedAt < 0) exhaustedAt = i;
        noFree++; rows.push(null); return;
      }
      rows.push({row, mirror: !!q.mirror});
    });
    return {rows, exhaustedAt, noFree, customClash, occupiedClash, dupClash};
  }
  function queueRecords() {
    if (!burnLayout()) {
      alert("FF layout not loaded — reload the page before burning the queue");
      return null;
    }
    // Row choice, `old` values and direct-write words all come from this
    // read: a disturbed one must never feed a burn, clash or no clash.
    if (D.read_stable === false) {
      alert("The last card read was disturbed, so its rows cannot be trusted. " +
            "Nothing was checked or burned. Scan the card again, then add the plan again.");
      return null;
    }
    const res = assignRows(burnQueue);
    if (res.exhaustedAt >= 0) {
      alert(`no free row after the last record for ${res.noFree} queued ` +
            `word(s)' block — shrink the queue`);
      return null;
    }
    if (res.occupiedClash.length) {
      alert(`Row(s) ${[...new Set(res.occupiedClash)].join(", ")} already hold data on this card, ` +
            `so they cannot be burned. Scan the card again and rebuild the plan.`);
      return null;
    }
    if (res.dupClash.length) {
      alert(`Row(s) ${[...new Set(res.dupClash)].join(", ")} are used by two queue entries. ` +
            `Remove one of them before burning.`);
      return null;
    }
    return res.rows.map((r, i) => ({row: r.row, value: burnQueue[i].word >>> 0,
                                    old: (D.rows || {})[r.row] || 0,
                                    mirror: r.mirror,
                                    kind: burnQueue[i].kind || "ff"}));
  }
  function queuePlanRecords() {
    // single queue path for the master plan: queues every SELECTED record
    // in master burn order — FPF option-bit direct rows first, FF words by burnRank,
    // IFF macros last — skipping records already in the queue (one word,
    // one row). FF mirror follows the burn form's "burn mirror row too"
    // setting; direct/IFF rows are FIXED (customRow), never mirrored.
    const mirror = document.getElementById("gb-mirror").checked;
    const queued = queuedKeys();
    let n = 0, unselected = 0, already = 0, total = 0;
    for (const e of masterPlanEntries()) {
      total++;
      if (queued.has(entryQueueKey(e))) { already++; continue; }
      if (!entrySelected(e)) { unselected++; continue; }
      if (e.row === undefined) queueAdd(e.word, "master plan", undefined, mirror, "ff");
      else queueAdd(e.word, "master plan", e.row, false, e.kind);
      n++;
    }
    const why = `plan holds ${total} record(s): ${n} queued now, ${already} already in queue, ` +
      `${unselected} unselected (default-off = already present in the fuse; "select all" forces them on)`;
    if (!n) { note("nothing new to queue — " + why, "warnl"); return; }
    note(`${n} record(s) queued in master order (direct → FF → IFF) — ${why} — review the queue, then start the campaign in burn mode`, "okl");
  }
  document.getElementById("plan-queue-all").onclick = queuePlanRecords;
  window.__queueRecords = queueRecords;   // payload builder (tests + reuse)
  window.__masterPlanEntries = masterPlanEntries;
  window.__setManualSelected = setManualSelected;
  document.getElementById("plan-sel-all").onclick = () => setAllPlanWordsSelected(true);
  document.getElementById("plan-sel-none").onclick = () => setAllPlanWordsSelected(false);
  // task 26: the INTENDED-state panel (top-level scope) renders from this
  // exact planner and queues through this exact path — single source.
  window.__suggestPlan = suggestPlan;
  window.__ffEffect = ffEffect;
  // t125 suite seam: the REAL allocator and the layout setter, so the
  // p70 leg can push a synthetic (chain,block) record map through
  // production assignRows without booting a third mock server — never a
  // fork of the allocation logic (rev-123 B3 leg).
  window.__assignRows = assignRows;
  window.__setFfLayout = l => { ffLayout = l; };
  // task 32: the proposed panel reads/writes the SAME selection state.
  window.__planWordSelected = planWordSelected;
  window.__setPlanWordSelected = setPlanWordSelected;
  window.__setAllPlanWordsSelected = setAllPlanWordsSelected;
  // row assignment for the master plan = this exact allocator over the exact
  // queue order, the SELECTED words and the exact mirror setting "Queue the
  // full plan" will read — proposed rows ARE the rows the queue will assign,
  // allocated ONCE globally so no two words can ever share a row.
  window.__planRowAssignment = () => {
    const {entries} = masterEntries();
    const asg = assignRows(entries);
    if (asg) {
      asg.rows = asg.rows.slice(burnQueue.length);
      if (asg.exhaustedAt >= 0) asg.exhaustedAt -= burnQueue.length;
    }
    return asg;
  };
  window.__queueProposedBurns = () => { queuePlanRecords(); switchTab("glitch"); };
  // P2 guide bridge: Simple mode CALLS the very functions the live layer
  // already wires (never copies) — Scan rides the fullDump path, Rescan =
  // populateGpuSel (ghost-BDF fix intact) + an immediate live poll.
  window.__guideRunScan = () => fullDump();
  window.__guideRescan = () => { populateGpuSel(); fetchLive(true); };
  // P3 guide bridge — same rule, never a fork: the ONE campaign-parameter
  // builder is exposed, the picker composes its queue through the existing
  // queueAdd/renderQueue path (replaceGuideQueue below), and the guide's
  // Check the plan / typed-BURN gate drive the REAL flows: runCheckQueue
  // is the existing handler extracted unchanged, and __guideArmBurn runs
  // the EXACT button handler (its source shape is pinned by task17, so
  // the guide clicks the button itself — for a moment un-disabled, which
  // only skips a CLIENT convenience gate; every server gate — fingerprint,
  // arm token, Goldilocks, identity — runs unchanged and its refusal comes
  // back verbatim through the one-line __burnVerdict observer).
  window.__campaignBody = campaignBody;
  window.__guideQueueState = () => ({n: burnQueue.length, checked: !!checkFp,
                                      expired: checkRanOut()});
  window.__guideWindowState = () => windowPillView().t;
  window.__guideTargetBdf = () => targetBdf;   // v2 minor (d): plan/check/start skew
  window.__guideQueueHasPicker = () => burnQueue.some(q => q.src === "feature picker");
  window.__guidePickerQueueCount = () =>
    burnQueue.filter(q => q.src === "feature picker").length;
  window.__guideComposeQueue = replaceGuideQueue;
  window.__guideCheckQueue = runCheckQueue;
  // P4b guide bridge — the IDENTITY stage plans through GET
  // /api/rebrand/plan (guide scope) and pushes the records through THIS
  // closure's queueAdd, so dedup (TASK69-DUP), burn order and the
  // check -> arm -> burn chain stay the single shipped implementation —
  // exactly what rebrand_plan's docstring binds ("burning still goes
  // through the queue").
  // task 207: the recs handed to __guideIdentityAdd carry the rows the
  // SERVER picked for /api/rebrand/plan?sku=80&taken=<queue rows> — the
  // guide's a100PlanLoad passes the current burn queue's footprint as
  // `taken`, so the pair is planned onto rows the session queue does not
  // already hold. This closure stays a dumb pusher (word dedup + queueAdd);
  // the queue-awareness lives in the plan fetch, never re-derived here.
  window.__guideIdentityQueueState = () => burnQueue.filter(q =>
    IDENTITY_WORDS.indexOf((q.word >>> 0)) >= 0).length;
  // task 43 consent retract: remove EXACTLY the un-burned identity rows
  // (capability rows untouched); same queue path, check latch cleared.
  window.__guideIdentityClear = () => {
    for (let i = burnQueue.length - 1; i >= 0; i--)
      if (IDENTITY_WORDS.indexOf((burnQueue[i].word >>> 0)) >= 0)
        burnQueue.splice(i, 1);
    checkFp = null; G.armRes = null; renderQueue();
    return burnQueue.length;
  };
  window.__guideIdentityAdd = (recs) => {
    const dup = recs.filter(r =>
      burnQueue.some(q => (q.word >>> 0) === (r.word >>> 0)));
    if (dup.length) return {dups: dup.map(d => d.label)};
    dropIdRecords();     // the A100 stage replaces an ID typed in Advanced
    for (const r of recs) queueAdd(r.word, r.label, r.row, false);
    return {added: recs.length};
  };
  window.__guideVbRom = () => vbRom;   // the Advanced card's live selection
  window.__guideArmBurn = () => new Promise(resolve => {
    // the SAME node the guide shows in step 5 (may live outside the
    // Advanced pane right now — resolve through mountBurn's captured ref)
    const b = (G.burnEls && G.burnEls.find(e => e.id === "bq-armburn"))
              || $("bq-armburn");
    let done = false;
    const finish = (r) => { if (!done) { done = true; window.__burnVerdict = null; resolve(r); } };
    if (!b) { if (window.__burnGateConsume) window.__burnGateConsume();
      return finish({error: "the burn trigger button is missing — reload the page"}); }
    window.__burnVerdict = finish;
    // 227d F20: the ADVANCED bq-armburn confirm is gone (DOM card is that
    // gate), but the guide's typed-BURN ritual KEEPS its native OTP
    // confirm — p3-verify pins it ("the REAL irreversible-OTP confirm
    // fired and was answered (dialog not stubbed)"). __guideArmTick marks
    // this click so the queue_start handler runs the confirm for the
    // guide path only; every server gate (fingerprint, arm token,
    // Goldilocks, identity) runs unchanged behind it.
    const c0 = window.confirm; let asked = null;
    window.confirm = (m) => { const r = c0(m); asked = r; return r; };
    window.__guideArmTick = true;
    const was = b.disabled; b.disabled = false; b.click(); b.disabled = was;
    window.__guideArmTick = false;
    window.confirm = c0;
    if (asked === false) return finish({cancelled: true});
    if (asked === null) return finish({error:
      "burn flow stopped before the confirm — see the on-screen alert (nothing was armed)"});
    setTimeout(() => finish({error:
      "burn flow produced no server verdict — see the Glitch & Burn tab"}), 20000);
  });
  function replaceGuideQueue(entries) {
    // The picker owns only its own entries — manual/custom Advanced rows
    // in the queue stay untouched. One word, one row, server burn order:
    // queueAdd pushes → normalizeQueue → renderQueue (localStorage write).
    for (let i = burnQueue.length - 1; i >= 0; i--)
      if (burnQueue[i].src === "feature picker") burnQueue.splice(i, 1);
    // Merge direct entries per row before queueing: ECC and OpenGL can both
    // target the same row with different delta bits, and the server rejects
    // a last-wins collision, so OR each later delta into the first entry.
    const directByRow = new Map();
    const merged = [];
    for (const q of entries || []) {
      if (q.kind !== "direct") { merged.push(q); continue; }
      const seen = directByRow.get(String(q.row));
      if (seen) seen.delta = (seen.delta | q.delta) >>> 0;
      else {
        const copy = Object.assign({}, q);
        directByRow.set(String(q.row), copy);
        merged.push(copy);
      }
    }
    for (const q of merged) {
      // plan queue -> the EXACT client entry schema:
      //   {kind:"ff",row,word,old}     -> word=word,  customRow=row, ff
      //   {kind:"iff",row,word}        -> word=word,  customRow=row, iff
      //   {kind:"direct",row,delta}    -> word=old|delta, customRow=row, direct
      // Direct writes are delta burns: queueRecords sends value=word, and
      // direct_policy/check_queue compute the delta as value & ~current —
      // so word must be the FULL target (dump row | plan delta), the same
      // pure-0->1 target every burn path validates. old comes from the
      // shown dump, exactly as queueRecords reads it.
      const word = q.kind === "direct"
        ? ((((D.rows || {})[String(q.row)] || 0) | q.delta) >>> 0)
        : q.word;
      queueAdd(word, "feature picker", q.row, false, q.kind);
    }
    if (!(entries || []).length) { checkFp = null; G.armRes = null; renderQueue(); }
    return burnQueue.length;
  }
  document.getElementById("queue-clear").onclick = () => { burnQueue = []; checkFp = null; G.armRes = null; renderQueue(); };
  document.getElementById("cq-row").oninput = document.getElementById("cq-value").oninput = () => {
    const v = parseInt($("cq-value").value, 16);
    const el = document.getElementById("cq-decode");
    if (isNaN(v)) { el.innerHTML = ""; return; }
    const f = ffDecode(v);
    const ef = ffEffect(v);
    el.innerHTML = `decode: chain ${f.ch} · ${f.iff ? '<b class="warn">IFF — REFUSED (bit 5 set)</b>' : `block ${f.blk} · data 0x${f.data.toString(16)}`} · ${esc(ef.key)}`;
  };
  document.getElementById("cq-add").onclick = () => {
    const rowStr = document.getElementById("cq-row").value.trim();
    const row = +rowStr;
    if (rowStr === "" || !Number.isInteger(row)) {
      alert("custom record: target row is empty — type a row or press 'first free FF row'; no default row is assumed");
      return;
    }
    const vStr = document.getElementById("cq-value").value.trim();
    const v = parseInt(vStr, 16);
    if (vStr === "" || isNaN(v)) { alert("custom record: value is empty — type the FF record hex word"); return; }
    const mirror = document.getElementById("cq-mirror").checked;
    queueAdd(v, `custom row ${row}${mirror ? " + mirror" : ""}`, row, mirror);
  };
  document.getElementById("cq-firstfree").onclick = () => {
    const r = firstBlankFFRow();
    if (r === null) {
      alert("no blank FF row (≥222) in the loaded dump — run a full dump first (⟳ on the Fuse Explorer tab)");
      return;
    }
    const el = document.getElementById("cq-row");
    el.value = String(r);
    el.dispatchEvent(new Event("input"));
  };
  // The A100 ID is part of the master plan; this field only swaps it for
  // another ID. The new pair REPLACES any queued ID pair: two pairs would
  // waste rows and the later one would win (TASK69-DUP).
  document.getElementById("plan-devid-add").onclick = () => {
    const noteEl = document.getElementById("plan-devid-note");
    const say = (cls, t) => { noteEl.innerHTML = `<span class="${cls}">${esc(t)}</span>`; };
    const typed = document.getElementById("plan-devid").value.trim();
    const dv = /^(0x)?[0-9a-f]{3,4}$/i.test(typed) ? parseInt(typed, 16) : NaN;
    // bit 15 of the ID lives in the NEXT fuse block, so a pair of records
    // cannot carry it: 0xA0B5 would silently burn as 0x20B5
    if (!(dv >= 0x100 && dv <= 0x7FFF)) {
      say("warn", "Type an ID from 0x0100 to 0x7FFF, for example 0x20F1. Nothing was queued."); return; }
    const name = "0x" + dv.toString(16).toUpperCase().padStart(4, "0");
    // data = devid << 1: the DATA word's low bit is always 0 by construction
    const words = [encFF(2, 37, dv << 1), encFF(2, 38, dv << 1)];
    if (words.every(w => (lastWinsStatus(w) || {}).state === "present")) {
      say("warn", `This card already has the ID ${name}. Nothing was queued.`); return; }
    if (words.every(w => burnQueue.some(q => (q.word >>> 0) === w))) {
      say("warn", `${name} is already in the queue. Nothing was added.`); return; }
    const swapped = dropIdRecords();
    for (const w of words)
      queueAdd(w, IDENTITY_WORDS.includes(w) ? "master plan" : "custom device ID", undefined, false, "ff");
    say("ok", `${name} is queued` + (swapped ? " in place of the ID that was there." : ".") +
      (IDENTITY_WORDS.includes(words[0]) ? "" : " Queue the full plan will keep it and leave out the A100 ID."));
  };

  // ---- target GPU selector (live Goldilocks state) ----
  function gpuOption(g, defBdf) {
    const badge = g.goldilocks ? "● Goldilocks" :
                  g.error ? "⚠ unreadable" : "locked";
    return `<option value="${esc(g.bdf)}">${esc(g.bdf)} — ${badge}` +
      (g.bdf === defBdf ? " (default)" : "") + `</option>`;
  }
  async function loadGpus() {
    try {
      const j = await jget("/api/gpus");
      if (j.error && !(j.gpus || []).length) {
        const p = $("gb-gpustate");
        uiText(p, "⚠ " + j.error); uiCls(p, "pill badl");
        return;
      }
      const sel = $("gb-gpu");
      followNote("gb-follow", j.default_note);
      const prev = targetBdf || j.default;
      const sig = (j.gpus || []).map(g => g.bdf + (g.goldilocks ? "+" : "-")).join();
      if (sel.dataset.sig !== sig) {           // rebuild only when the set changes
        sel.dataset.sig = sig;
        sel.innerHTML = (j.gpus || []).map(g => gpuOption(g, j.default)).join("");
        const match = (j.gpus || []).find(g => g.bdf === prev) || (j.gpus || [])[0];
        if (match) { sel.value = match.bdf; targetBdf = match.bdf; }
      }
      updateGpuState(j);
    } catch (e) {}
  }
  function updateGpuState(j) {
    const g = (j.gpus || []).find(x => x.bdf === targetBdf);
    const pill = $("gb-gpustate");
    goldilocksNow = !!(g && g.goldilocks);
    // 227d F19: the window pill may be riding the four-check fallback
    // (no register verdict) — refresh it whenever the four-check moves.
    renderWindowPills();
    if (!g) {
      uiText(pill, "no GA100 detected"); uiCls(pill, "pill warnl");
    } else if (g.goldilocks) {
      // 4-check privilege unlock (dsov/crc/priv/fpf) — survives Revert VRM
      // until power cycle. It is NOT the burn window; label it honestly.
      if (windowOk) {
        uiText(pill, "● Goldilocks — burn window OPEN");
        uiCls(pill, "pill okl");
      } else if (windowState.bad.length === 1 &&
                 windowState.bad[0] === "FUSECTRL_PLM") {
        // …075 re-locks PLM bit-4 seconds after Goldilocks — the card IS
        // Goldilocks and burns are allowed (cmd-bit guard); do not tell
        // the owner to glitch an already-Goldilocks card.
        uiText(pill, "● Goldilocks — PLM re-lock, burns allowed");
        uiCls(pill, "pill okl");
      } else {
        uiText(pill, "● unlocked — window closed (glitch to open)");
        uiCls(pill, "pill warnl");
      }
    } else if (g.error) {
      uiText(pill, "⚠ " + g.error); uiCls(pill, "pill badl");
    } else {
      uiText(pill, "locked (DSOV=" + g.dsov + ") — glitch first");
      uiCls(pill, "pill");
    }
    uiPaint("gb-gpuserial", $("gb-gpuserial"),
      (g.serial ? "SN " + esc(g.serial) : "no serial") +
      (g.driver ? " · driver " + esc(g.driver) : " · no driver"));
    updateQueueCard();
  }
  $("gb-gpu").onchange = () => {
    targetBdf = $("gb-gpu").value; payloadChecked = null;
    updateQueueCard();
    $("gb-checkresult").innerHTML = "";
    $("gb-editwarn").style.display = "none";
    loadGpus();
    loadLayout();
    loadMasterPlan();   // task 221b: the plan is per-card — follow the GPU selection
  };
  loadGpus();   // refreshed on demand + when the Glitch tab is shown
  // goldilocksNow gates the Arm & burn button; the window state changes
  // outside any tab interaction (campaigns, decay, reverts) — poll it.
  setInterval(loadGpus, 3000);

  // ---- FF placement policy (row map + budget + live row hint) ----
  let ffLayout = null;
  function renderFfMap() {
    const L = ffLayout;
    if (!L || !L.burn_zone) return;
    const total = L.ff_end - L.ff_start + 1;
    const seg = (a, b, cls, label) => {
      if (b < a) return "";
      const w = ((b - a + 1) / total * 100).toFixed(2);
      // 227b F14: the label ellipsizes inside narrow segments (CSS) and the
      // FULL text always rides the title — clipped glyphs are gone.
      return `<div class="seg ${cls}" style="width:${w}%" ` +
        `title="rows ${a}–${b} · ${esc(label)}"><span>${label}</span></div>`;
    };
    const de = (typeof L.ff_dec_end === "number") ? L.ff_dec_end : L.ff_end;
    // SM/revert reserves only mean something BELOW the decoder boundary;
    // when the boundary moved down (bit5 IFF terminator) they fall inside
    // the IFF stream and are not usable append space.
    const zonesLive = L.sm_zone[0] <= de;
    $("gb-ffmap").innerHTML =
      seg(L.ff_start, L.last_occupied, "occ", `boot FFs · ${L.occupied_count}`) +
      seg(L.last_occupied + 1, L.burn_zone[0] - 1, "buf", `buffer ${L.buffer}`) +
      seg(L.burn_zone[0], L.burn_zone[1], "zone", `BURN ZONE · ${L.free_in_zone} free`) +
      (zonesLive ? seg(L.sm_zone[0], L.sm_zone[1], "smr", `SM reserve ${L.sm_reserve}`) : "") +
      (zonesLive ? seg(L.revert_zone[0], L.revert_zone[1], "rev", `revert ${L.tail_reserve}`) : "") +
      (de < L.ff_end ? seg(Math.max(de + 1, L.ff_start), L.ff_end, "iff", `IFF instructions · burn = brick`) : "");
    const boundNote = de < L.ff_end
      ? ` · decoder boundary row <b>${de}</b> (bit5 IFF terminator) — rows ` +
        `<b>${de + 1}–${L.ff_end}</b> are IFF boot-stream instructions, ` +
        `NOT append space (burning one arms it — the …075 brick)` : "";
    $("gb-budget").innerHTML = (L.global_zone_empty
      ? `global burn zone empty — last boot FF row <b>${L.last_occupied}</b>; ` +
        `placement is <b>per-block</b>: each record lands after its own ` +
        `block's last record (rows ${L.ff_start}–${de})`
      : `safe zone rows <b>${L.burn_zone[0]}–${L.burn_zone[1]}</b> · <b>${L.free_in_zone}</b> free · last boot FF: row ${L.last_occupied}`)
      + boundNote;
    const cq = $("cq-row");
    if (cq) cq.max = de;   // queue row input cannot even be typed above the boundary
    // B25: never rewrite the user's typed row — updateRowHint shows the zone
    // verdict for whatever row is in the field (a deliberate probe of the SM
    // reserve must survive tab switches and layout refreshes).
    updateRowHint();
  }
  function updateRowHint() {
    const hint = $("gb-rowhint");
    const rv = +$("gb-row").value;
    if ($("gb-row").value.trim() === "" || !Number.isInteger(rv)) {
      hint.innerHTML = "row —"; hint.className = "pill"; return;
    }
    if (!ffLayout || !ffLayout.burn_zone) { hint.innerHTML = "row —"; hint.className = "pill"; return; }
    const L = ffLayout;
    let txt, cls;
    if (L.global_zone_empty) {
      // Task 31 (chain-keyed per rev-123 B3): on an already-burned
      // card the global zones are display only — the verdict for a typed
      // row is per (chain, block) (blank + after that record's own last
      // row), which the server enforces at burn time.
      txt = `row ${rv}: per-record placement — must be blank and after its own (chain,block) last record`;
      cls = "warn";
    }
    else if (rv >= L.burn_zone[0] && rv <= L.burn_zone[1]) { txt = `row ${rv}: ✓ safe zone`; cls = "ok"; }
    else if (rv < L.ff_start || rv > L.ff_end)       { txt = `row ${rv}: ✗ outside FF region`; cls = "bad"; }
    else if (L.ff_dec_end != null && rv > L.ff_dec_end)
      { txt = `row ${rv}: ✗ IFF instruction stream (boundary row ${L.ff_dec_end}) — burning arms a boot instruction and bricks the card`; cls = "bad"; }
    else if (rv <= L.last_occupied)                  { txt = `row ${rv}: ✗ occupied (boot FF)`; cls = "bad"; }
    // rev-123 B4: the buffer is headroom for the LEGACY global-zone
    // rule, not a hardware limit — the combined planner fills it under
    // the hard rules (blank + per-(chain,block) last-wins + below the
    // card's IFF floor). Neutral label, matching the layout strip.
    else if (rv < L.burn_zone[0])                    { txt = `row ${rv}: buffer (planner may use)`; cls = ""; }
    else if (rv >= L.revert_zone[0])                 { txt = `row ${rv}: ✗ revert tail (keep free)`; cls = "bad"; }
    else if (rv >= L.sm_zone[0])                     { txt = `row ${rv}: ✗ SM reserve (keep free)`; cls = "bad"; }
    else                                             { txt = `row ${rv}: ✗`; cls = "bad"; }
    hint.className = "pill";
    hint.innerHTML = `<b class="${cls}">${txt}</b>`;
  }
  $("gb-row").oninput = () => { invalidateChecked(); updateRowHint(); };
  let LAYOUT_WAIT_TIMER = null;
  async function loadLayout() {
    try {
      const q = targetBdf ? "?bdf=" + encodeURIComponent(targetBdf) : "";
      const j = await jget("/api/ff/layout" + q);
      if (j.error) {
        // task 231 FIX1: same amber waiting law as the plan face — a
        // held card is a wait, never an error face.
        if (busyHoldError(j.error)) {
          $("gb-budget").innerHTML = `<b class="warn">waiting — the card is ` +
            `busy with another operation; nothing has changed.</b>`;
          if (LAYOUT_WAIT_TIMER) clearTimeout(LAYOUT_WAIT_TIMER);
          LAYOUT_WAIT_TIMER = setTimeout(loadLayout, 4000);
          return;
        }
        $("gb-budget").textContent = "⚠ " + j.error; return;
      }
      ffLayout = j;
      renderFfMap();
    } catch (e) {}
  }
  loadLayout();
  // task 221b: the master burn plan's server fetch — alongside loadLayout
  // (the other advanced-tab server data), re-fetched on every dump change
  // exactly like the plan render flow. Fail-closed: a refused/failed fetch
  // leaves MASTER_PLAN = {__error} and renderPlan shows the refusal — the
  // page NEVER falls back to a client-side recipe (221b single-source rule).
  async function loadMasterPlan() {
    const seq = ++MASTER_PLAN_SEQ;
    try {
      // task 222: while browsing a saved dump the plan MUST be that
      // dump's plan (?dir=, server computes from the saved rows) — the
      // live card's plan on a saved-dump view showed the wrong GPU's
      // burns (owner bug). Back-to-current restores the live plan.
      const q = HIST ? "?dir=" + encodeURIComponent(HIST.dir)
                     : (targetBdf ? "?bdf=" + encodeURIComponent(targetBdf) : "");
      const j = await jget("/api/master_plan" + q);
      if (seq !== MASTER_PLAN_SEQ) return;   // a newer fetch wins
      // task 231 FIX1: a transient busy 409 (card_lock contention — the
      // verbatim "card busy — another fuse operation holds the lock" and
      // the 226b lock wording) is NOT a refusal: amber waiting face with
      // a 4 s auto-retry (5 min cap, then Retry). Substantive refusals
      // keep the red face. HARD RULE: waiting never falls back to a
      // saved-dump source — the same fetch simply retries.
      if (j && j.error && busyHoldError(j.error)) {
        if (!MASTER_PLAN || !MASTER_PLAN.__waiting) PLAN_WAIT_T0 = Date.now();
        MASTER_PLAN = {__waiting: planErrText(j.error)};
        renderPlan();
        schedulePlanWait();
        return;
      }
      PLAN_WAIT_T0 = 0;
      MASTER_PLAN = (j && !j.error) ? j : {__error: (j && j.error) || "empty payload"};
    } catch (e) {
      if (seq !== MASTER_PLAN_SEQ) return;
      MASTER_PLAN = {__error: String(e)};
    }
    renderPlan();
  }
  function schedulePlanWait() {
    if (PLAN_WAIT_TIMER) { clearTimeout(PLAN_WAIT_TIMER); PLAN_WAIT_TIMER = null; }
    if (planWaitCapped()) { renderPlan(); return; }   // face offers Retry
    PLAN_WAIT_TIMER = setTimeout(loadMasterPlan, 4000);
  }
  loadMasterPlan();

  // ---- pico port selector ----
  let portOk = true;   // false = nothing startable; gates campaign start
  async function loadPorts() {
    try {
      const j = await jget("/api/ports");
      portOk = j.default != null;   // server returns null when nothing is present
      const sel = $("gc-port");
      const cur = (sel.value && sel.value.indexOf("scanning") < 0) ?
                  sel.value : (j.default || "");
      const ports = (j.ports || []).slice().
        sort((a, b) => (a.pico ? 0 : 1) - (b.pico ? 0 : 1));
      const label = p =>
        (p.byid ? `${esc(p.byid)} (${esc(p.path)})` : esc(p.path)) +
        (p.pico ? " (pico)" : p.vendor ? ` — ${esc(p.vendor)}` : "");
      sel.innerHTML = ports.map(p =>
        `<option value="${esc(p.path)}" ${p.path === cur ? "selected" : ""}>` +
        label(p) + `</option>`).join("") ||
        `<option value="" disabled selected>no pico detected</option>`;
      $("gc-portnote").textContent = j.note || "";
      $("gc-start").disabled = !portOk || goldilocksNow;
      $("gc-start").title = !portOk ? "no pico detected — ⟳ rescan"
        : goldilocksNow ? "card is already Goldilocks — burn now via "
          + "Arm & burn queue" : "";
    } catch (e) {}
  }
  $("gc-ports-refresh").onclick = loadPorts;
  $("gc-flash").onclick = async () => {
    const b = $("gc-flash"), st = $("gc-flashstate");
    if (goldilocksNow) {   // click race between render ticks: refuse
      st.className = "bad";
      st.textContent = "⚠ card is Goldilocks — flashing the pico would "
        + "drop the VRM hand-off; revert or power-cycle first";
      return;
    }
    b.disabled = true; st.className = "note";
    st.textContent = "rebooting pico into BOOTSEL, writing uf2… (~15 s)";
    try {
      const j = await jpost("/api/pico/flash", {port: $("gc-port").value});
      if (j.error) {
        st.className = "bad";
        st.textContent = "⚠ flash: " + j.error +
          (j.steps && j.steps.length ? " — " + j.steps.join("; ") : "");
      } else {
        st.className = j.banner ? (j.fw_marker ? "ok" : "warn") : "warn";
        st.textContent = "flashed " + (j.uf2 || "").split("/").pop() + ": " +
          (j.banner || "wrote ok but " + (j.note || "port did not return"));
      }
    } catch (e) { st.className = "bad"; st.textContent = "⚠ " + e; }
    b.disabled = false;
    loadPorts();          // the port re-enumerates after a flash
  };
  loadPorts();

  // task 67 (UX66 F1/F6) + task 68 (owner verdict on UX66 F2): the ONE
  // burn trigger on the page — label carries the queue size and, after a
  // queue_start, the remaining token seconds; the one-line refusal reason
  // is visible next to it, not only in a tooltip. The payload panel is a
  // read-only row probe; it can no longer arm or burn.
  function updateQueueCard() {
    const btn = $("bq-armburn");
    if (!btn) return;
    let label = "⚡ Arm & burn queue (" + burnQueue.length + ")";
    if (armToken && Date.now() < armExpiry)
      label += " · armed " + Math.ceil((armExpiry - Date.now()) / 1000) + "s";
    uiText(btn, label);
    // task 222 HARD-GATE: you cannot queue-and-burn a card you are not
    // displaying — while a saved dump is on screen the burn trigger is
    // disabled with the reason visible, Back-to-current restores it.
    const reason = HIST
      ? "browsing a saved dump — arming/burning is disabled while browsing; press Back to current first"
      : !burnQueue.length ? "queue empty — add records below"
      : campaignRunning ? "campaign already running"
      : !targetBdf ? "no GPU selected"
      : !checkFp ? "run Check queue first — a passing read-only check of " +
          "this exact queue is required before burning"
      : checkRanOut() ? "the last check is more than " + checkFreshMin +
          " min old — run Check queue again before burning"
      : !(windowOk || goldilocksNow)
        ? "Not glitched into the safe window yet — run the glitch step " +
          "first; arming stays locked until then." : "";
    uiDis(btn, !!reason);
    // 227b F13: the visible line is plain guidance; the raw register truth
    // (DSOV/window poll state) is demoted to the tooltip for operators.
    uiAttr(btn, "title", (reason && !(windowOk || goldilocksNow) && burnQueue.length && targetBdf && checkFp && !campaignRunning && !HIST)
      ? "internal state: burn window not open (window poll " +
        (windowOk ? "open" : "closed") + ", goldilocks " +
        (goldilocksNow ? "yes" : "no") + " — DSOV/CRC/PLM registers per " +
        "/api/live poll); arming unlocks once the window is open"
      : reason || "arm (Goldilocks + identity gate) and start the " +
      "burn campaign in ONE server call — irreversible OTP writes");
    const r = $("bq-reason");
    // 227d F19 (227e F19): an ENABLED Arm must never sit under the stale
    // "run Check queue first" lock copy — on every gate-state change the
    // line is rewritten to the CURRENT state. reason === "" here means the
    // full unlock chain holds (queue + passing check + window), so the
    // check-passed sentence is the truth, not a leftover.
    if (r) uiText(r, reason || "check passed — armed for this exact queue, " +
      checkFreshMin + " min");
  }
  setInterval(updateQueueCard, 1000);

  // Truthful burn-window indicator (UX66 F3): /api/live carries the
  // read-only window verdict computed by the server poller (window_ok +
  // window_checks). ONE poll computes windowState; every window widget
  // renders from it — no second source of truth.
  function windowPillView() {
    const s = windowState.state;
    // OPEN with a leftover bad name = PLM-only re-lock: burnable (the
    // execution guard needs only the FUSECTRL cmd bits), so it says OPEN
    // — "closed" must mean CANNOT burn, nothing else (owner, 3x).
    if (s === "OPEN") return {t: "burn window: OPEN" +
        (windowState.bad.length ? " — PLM re-lock, burns allowed" : ""),
        c: "pill okl"};
    if (s === "n/a") {
      // 227d F19 (227e F19): no register-level verdict available (the mock
      // /api/live branch carries no window_ok) — do NOT rot at "n/a" beside
      // an enabled permanent-write control. Fall back to the /api/gpus
      // four-check Goldilocks verdict, the SAME gate that unlocks arming
      // (windowOk || goldilocksNow). A false four-check keeps the honest
      // n/a — CLOSED faces never lie.
      if (goldilocksNow) return {t: "burn window: OPEN", c: "pill okl"};
      return {t: "burn window: n/a", c: "pill warnl"};
    }
    return {t: "burn window: closed" + (windowState.bad.length ? " (" + windowState.bad.join(", ") + ")" : ""),
            c: "pill"};
  }
  function renderWindowPills() {
    const v = windowPillView();
    const el = $("bq-window");
    if (el) { uiText(el, v.t); uiCls(el, v.c); }
  }
  async function pollWindow() {
    try {
      const j = await jget("/api/live");
      if (j.window_ok === undefined) {
        windowState = {state: "n/a", bad: []};
      } else if (j.window_ok) {
        windowState = {state: "OPEN", bad: []};
      } else {
        const checks = j.window_checks || [];
        // Binary by owner decision: the live check IS the truth — all
        // window checks pass = OPEN, anything fails = CLOSED. The 2 s
        // poll shows decay as OPEN->closed; no third state. (The card's
        // 4-check privilege unlock survives Revert until power cycle —
        // that is a different fact, shown on the GPU badge, not a window.)
        windowState = {state: "closed",
                       bad: checks.filter(c => !c.ok).map(c => c.name)};
      }
      windowOk = windowState.state === "OPEN";
    } catch (e) {}
    renderWindowPills();
    updateQueueCard();
  }
  // task 224: handle kept — the burn-window poll rides /api/live, so the
  // dump browser freezes it with every other refresh (pausePoll/resumePoll).
  winTimer = setInterval(pollWindow, 2000);
  pollWindow();

  // ---- burn value source: typed hex, or grabbed from a dump row ----
  let payloadValue = null;        // set by the dump-row grab (verify target)
  function knownBlock(f) {
    if (f.ch === 1 && f.blk === 19) return " → FBP_DISABLE";
    if (f.ch === 1 && f.blk === 8) return " → GPC_DISABLE";
    return "";
  }
  function renderSrcDecode() {
    const el = $("gb-srcdecode");
    if ($("gb-srcmode").value !== "dump") { el.innerHTML = ""; payloadValue = null; return; }
    const sr = +$("gb-srcrow").value;
    const v = D.rows ? D.rows[sr] : undefined;
    if (v === undefined) {
      payloadValue = null;
      el.innerHTML = `<span class="warn">row ${sr} is not in the loaded dump — ` +
        `run a full dump first (⟳ on the Fuse Explorer tab)</span>`;
    } else if (typeof v !== "number" || v === 0 || v === 0xFFFFFFFF) {
      payloadValue = null;
      el.innerHTML = `<span class="warn">row ${sr} is blank in the dump — ` +
        `nothing to re-apply</span>`;
    } else {
      payloadValue = v;
      const f = ffDecode(v);
      el.innerHTML =
        `<span class="mono">dump row ${sr} → 0x${v.toString(16).toUpperCase().padStart(8, "0")}</span> · ` +
        `${f.iff ? '<b class="warn">IFF (invalidation — will be refused)</b>' : `FF ch${f.ch}·blk${f.blk}·d0x${f.data.toString(16)}`}` +
        `${knownBlock(f)} — verify this is the record you want, then Check`;
    }
  }
  $("gb-srcmode").onchange = () => {
    invalidateChecked();
    const dump = $("gb-srcmode").value === "dump";
    $("gb-dumpwrap").style.display = dump ? "" : "none";
    $("gb-typedwrap").style.display = dump ? "none" : "";
    renderSrcDecode();
  };
  $("gb-srcrow").oninput = () => { invalidateChecked(); renderSrcDecode(); };
  $("gb-value").oninput = invalidateChecked;
  $("gb-mirror").onchange = () => { invalidateChecked(); checkFp = null; G.armRes = null; renderQueue(); };

  // ---- burn-form targets derived from the CURRENT card's loaded dump ----
  // No burn-payload field may carry a value that was not derived from this
  // card's own dump or typed by the user: a pre-filled foreign default on
  // irreversible OTP fields masquerades as a computed target.
  function firstBlankFFRow() {
    // first blank row (0x0 / 0xFFFFFFFF) in the FF record region of the
    // loaded dump; null when no dump is loaded or none is blank.
    const rows = D.rows || {};
    if (!(D.row_count > 0)) return null;
    const de = ffDecEnd();   // blanks above the boundary are IFF slots,
    for (let r = 222; r <= de; r++) {   // never record append space
      const v = rows[r];
      if (v === 0 || v === 0xFFFFFFFF) return r;
    }
    return null;
  }
  function cardDevidFromDump() {
    // the card's own DEVID from its DEVIDA/B records (chain 2, block 37/38)
    // in the loaded dump; last record per block wins, so keep the last hit.
    const rows = D.rows || {};
    let devid = null;
    Object.keys(rows).map(Number).sort((a, b) => a - b).forEach(r => {
      const v = rows[r];
      if (typeof v !== "number" || v === 0 || v === 0xFFFFFFFF) return;
      const e = ffEffect(v);
      if (e.field === "DEVID") devid = e.devid;
    });
    return devid;
  }
  function refreshBurnFormDefaults() {
    const sr = $("gb-srcrow");
    if (!sr) return;   // glitch pane not built yet
    const blank = firstBlankFFRow();
    if (blank === null) {
      sr.value = "";
      sr.placeholder = "no blank FF row in this dump";
    } else {
      sr.value = String(blank);
      sr.placeholder = "first blank FF row (≥222)";
    }
    renderSrcDecode();
    updateRowHint();
    // an ID typed for one card must not survive a switch to another
    const own = cardDevidFromDump();
    const idKey = [8, 9, 10, 11, 12, 13, 14, 15].map(r => (D.rows || {})[r]).join() + ":" + own;
    if (refreshBurnFormDefaults.idKey !== idKey) {
      refreshBurnFormDefaults.idKey = idKey;
      $("plan-devid").value = "";
      $("plan-devid-note").textContent = own !== null && ![0x20C2, 0x2082, 0x20B5].includes(own)
        ? `This card already has the ID 0x${own.toString(16).toUpperCase()}, so the A100 ID starts unticked.` : "";
    }
    updatePreviewBtn();
  }

  // ---- read-only burn preview: ga100_burn's default preview mode inside
  // the UI. Works ANY time — CMD_READ is gated by FUSECTRL_PLM, not EFP —
  // no window, no arm, no token, and the server path cannot write fuses.
  function currentPayload() {
    const fromDump = $("gb-srcmode").value === "dump";
    const rowStr = $("gb-row").value.trim();
    return {row: rowStr === "" ? NaN : +rowStr,
            value: fromDump ? (payloadValue === null ? "" : "0x" + payloadValue.toString(16))
                            : $("gb-value").value.trim(),
            mirror: $("gb-mirror").checked};
  }
  function updatePreviewBtn() {   // enabled on row+value alone — no window/arm gate
    const p = currentPayload();
    let v = NaN;
    try { v = parseInt(p.value, 0); } catch (e) {}
    $("gb-preview").disabled = !(p.row >= 0 && p.row <= 487 &&
                                 Number.isInteger(v) && v >= 0 && v <= 0xFFFFFFFF);
  }
  ["gb-row", "gb-value", "gb-srcrow"].forEach(id =>
    $(id).addEventListener("input", updatePreviewBtn));
  ["gb-srcmode", "gb-mirror"].forEach(id =>
    $(id).addEventListener("change", updatePreviewBtn));
  updatePreviewBtn();
  refreshBurnFormDefaults();   // seed from the dump embedded in the page

  function decodeSpan(d) {
    if (!d) return `<span class="note">— not a live FF record</span>`;
    return `<span class="mono">chain=${d.chain}${d.iff ? "·IFF" : ""} ` +
      `block=${d.block} data=0x${d.data.toString(16).toUpperCase().padStart(4, "0")}</span>` +
      (d.name ? ` <b class="ok">→ ${esc(d.name)}</b>` : "");
  }
  function bitStrip(v, delta) {   // delta bits highlighted amber
    let h = "";
    for (let i = 31; i >= 0; i--) {
      const set = (v >>> i) & 1, d = (delta >>> i) & 1;
      h += `<span class="bitcell${set ? " bitset" : ""}${d ? " dbit" : ""}" ` +
           `title="bit ${i}${d ? " · delta (0→1)" : ""}">${i}</span>`;
    }
    return `<div class="bits">${h}</div>`;
  }
  function collisionBadge(c) {
    return c.last_wins === "WILL WIN"
      ? `<span class="pill okl">LAST-WINS: will win</span>`
      : `<span class="pill badl">LAST-WINS: will ${esc(c.last_wins)}</span>`;
  }
  function previewHtml(j) {
    const vcls = j.verdict === "SAFE TO BURN" ? "good"
               : j.verdict === "ALREADY BURNED" ? "warnv" : "";
    const rowsHtml = (j.rows || []).map(r =>
      `<div style="margin-top:8px"><b class="mono">row ${r.row}</b> ` +
      `<span class="pill${r.row_verdict === "SAFE TO BURN" ? " okl" : r.row_verdict === "ALREADY BURNED" ? " warnl" : " badl"}">${esc(r.row_verdict)}</span></div>` +
      `<div class="mono">${fmt(r.before)} <b class="warn">Δ ${fmt(r.delta)}</b> → ${fmt(r.after)}</div>` +
      (r.two_step
        ? `<div class="note">two-step: inert <span class="mono">${fmt(r.two_step.step_a_word)}</span> ` +
          `(Δ <span class="mono">${fmt(r.two_step.step_a_delta)}</span>) → arm chain Δ ` +
          `<span class="mono">${fmt(r.two_step.step_b_delta)}</span> — ${esc(r.two_step.note)}</div>`
        : "") +
      bitStrip(r.after, r.delta) +
      `<table><tr><th></th><th>word</th><th>FF decode</th></tr>` +
      `<tr><td>before</td><td class="mono">${fmt(r.before)}</td><td>${decodeSpan(r.decode_before)}</td></tr>` +
      `<tr><td>after</td><td class="mono">${fmt(r.after)}</td><td>${decodeSpan(r.decode_after)}</td></tr></table>`).join("");
    const c = j.collisions || {};
    const colHtml = `<div style="margin-top:10px"><b>collision scan · key ` +
      `chain${c.key ? c.key.chain : "?"}·block${c.key ? c.key.block : "?"}` +
      `${c.name ? " → " + esc(c.name) : ""}</b> ${collisionBadge(c)}` +
      ((c.records || []).length
        ? `<table><tr><th>row</th><th>word</th><th>decode</th></tr>` +
          c.records.map(x => `<tr><td class="mono">${x.row}</td><td class="mono">${fmt(x.word)}</td><td>${decodeSpan(x.decode)}</td></tr>`).join("") + `</table>`
        : c.own_row !== null && c.own_row !== undefined
        ? `<div class="note">record already present at this row (row ${c.own_row}) — re-burn is a no-op/ALREADY path</div>`
        : `<div class="note">no existing record with this key — the burn defines it</div>`) + `</div>`;
    const hz = j.hazards || {};
    const pl = j.plane || {};
    const plHtml = (pl.fields || []).length
      ? `<div style="margin-top:10px"><b>field-plane gate</b> ` +
        (pl.blocking
          ? `<span class="pill badl">REFUSED — ${esc(pl.reason || "")}</span>`
          : `<span class="pill okl">defective units stay masked</span>`) +
        `<table><tr><th>field</th><th>plane before</th><th>plane after</th>` +
        `<th>defective</th><th>dead units enabled after</th></tr>` +
        pl.fields.map(f =>
          `<tr><td>${esc(f.name)}</td>` +
          `<td class="mono">0x${f.before.toString(16).toUpperCase()}</td>` +
          `<td class="mono">0x${f.after.toString(16).toUpperCase()}</td>` +
          `<td class="mono">0x${f.defective.toString(16).toUpperCase()}</td>` +
          `<td class="mono${f.newly_enabled ? " bad" : f.enabled_defective ? " warn" : ""}">` +
          `0x${f.enabled_defective.toString(16).toUpperCase()}` +
          (f.newly_enabled ? ` <b class="bad">NEW</b>` : "") + `</td></tr>`).join("") +
        `</table><div class="note">a record's data word feeds EVERY logical field ` +
        `overlapping its block (last-wins per block) — e.g. block 8 carries the ` +
        `FBPA_DISABLE tail and the OPT_NVDEC_DISABLE bits 139-143 ` +
        `(ga100_ff.py:123) alongside GPC_DISABLE. The resulting plane must keep ` +
        `every DEFECTIVE bit disabled, or the card boots with dead silicon ` +
        `enabled (GFW stall, probe -EIO).</div></div>`
      : "";
    const hzHtml = hz.skipped
      ? `<div class="note" style="margin-top:8px">partial-landing hazards: skipped — ${esc(hz.skipped)}</div>`
      : `<div style="margin-top:8px"><b>partial-landing hazards</b> ` +
        `<span class="note">${(hz.hazards || []).length} hazard · ${hz.benign || 0} benign · ${hz.inert || 0} inert subset(s)</span>` +
        (hz.hazards || []).map(x =>
          `<div class="warn" style="margin-top:3px">⚠ ${x.row !== undefined && (j.rows || []).length > 1 ? `row ${x.row} ` : ""}partial Δ <span class="mono">${fmt(x.subset)}</span> ` +
          `lands <span class="mono">${fmt(x.word)}</span> (${decodeSpan(x.decode)}) — ${esc(x.effect)}</div>`).join("") +
        (hz.two_step_note ? `<div class="note" style="margin-top:3px">${esc(hz.two_step_note)}</div>` : "") + `</div>`;
    const tl = j.two_layout || {};
    const tlHtml = `<div style="margin-top:8px"><b>two-layout check</b> ` +
      `<span class="pill warnl">The Lab · unverified here</span><br>` +
      `<span class="note">If RWL were 1 this word = RIR write to row ` +
      `${tl.rir_row} bit ${tl.rir_bit}</span>` +
      (tl.rir_layout_warning
        ? `<div class="bad" style="margin-top:3px">⚠ RIR control-row region ` +
          `(rows 0–7) — check DEBUGCTRL before burning</div>` : "") + `</div>`;
    const strip = `<div class="frow" style="margin-top:10px">` +
      `<span class="pill ${j.window_ok ? "okl" : ""}">burn window ${j.window_ok ? "open" : "closed"} — not required for preview</span>` +
      `<span class="pill warnl">arm pending — auto-armed at burn (SENSE_CTRL)</span>` +
      `<span class="pill ${j.journal_uncertain ? "badl" : "okl"}">journal ${j.journal_uncertain ? "UNCERTAIN" : "clear"}</span></div>`;
    return `<div class="verdict ${vcls}" style="padding:8px 12px;margin-top:8px">` +
      `<b>${esc(j.verdict)} (preview)</b> — read-only, zero latching writes (row reads use the read command) · ` +
      `${esc(j.bdf || "")} · ${esc(j.ts || "")}</div>` +
      rowsHtml + colHtml + plHtml + hzHtml + tlHtml +
      (j.predicted ? `<div style="margin-top:8px"><b>predicted effect:</b> ${esc(j.predicted)}</div>` : "") +
      strip;
  }
  $("gb-preview").onclick = async () => {
    const p = currentPayload();
    const res = $("gb-previewresult");
    res.innerHTML = "previewing… (read-only — CMD_READ only, no window/arm needed)";
    let j;
    try { j = await jpost("/api/burn/preview", {...p, bdf: targetBdf || ""}); }
    catch (e) { res.innerHTML = `<span class="bad">⚠ ${esc(String(e))}</span>`; return; }
    if (j.error) { res.innerHTML = `<span class="bad">⚠ ${esc(j.error)}</span>`; return; }
    lastPreview = j;   // 178 item 10: PVA pairing — the preview a VERIFY result is checked against
    res.innerHTML = previewHtml(j);
  };

  $("gb-check").onclick = async () => {
    const res = $("gb-checkresult");
    const rowStr = $("gb-row").value.trim();
    const row = +rowStr;
    const fromDump = $("gb-srcmode").value === "dump";
    const value = fromDump ? (payloadValue === null ? "" : "0x" + payloadValue.toString(16)) : $("gb-value").value.trim();
    const mirror = $("gb-mirror").checked;
    // client-side refusal for empty inputs (UX only — the server check
    // stays authoritative): no burn target or value is ever assumed.
    if (rowStr === "" || !Number.isInteger(row)) {
      res.innerHTML = `<span class="bad">⚠ target row is empty — pick a row from the Fuse Explorer or the FF audit first; no default row is assumed</span>`;
      payloadChecked = null; updateQueueCard(); return;
    }
    if (value === "") {
      res.innerHTML = `<span class="bad">⚠ value is empty — type the hex word, or pick a non-blank source row in the dump</span>`;
      payloadChecked = null; updateQueueCard(); return;
    }
    res.innerHTML = "checking…";
    $("gb-editwarn").style.display = "none";
    const j = await jget(`/api/burn/check?row=${row}&value=${encodeURIComponent(value)}&mirror=${mirror ? 1 : 0}&bdf=${encodeURIComponent(targetBdf || "")}`);
    if (j.error) { res.innerHTML = `<span class="bad">⚠ ${esc(j.error)}</span>`; payloadChecked = null; return; }
    payloadChecked = {row, value, old: j.current, mirror, bdf: j.bdf || targetBdf};
    // A fresh check is a fresher reading of the SAME window checks — refresh
    // the shared windowState (one variable), never fork a second truth.
    const wc = j.guards || [];
    windowState = j.window_ok ? {state: "OPEN", bad: []}
      : {state: "closed", bad: wc.filter(g => !g.ok).map(g => g.name)};
    windowOk = windowState.state === "OPEN";
    renderWindowPills();
    updateQueueCard();   // refresh the queue-card gate against the fresh check
    // window checks are hard pass/fail; arm_pending bits open at burn time
    // (SENSE_CTRL restores EFP, WDATA_SECURE=0 opens FUSEWDATA_PLM) — amber.
    const guards = (j.guards || []).map(g =>
      `<div class="guardrow"><span class="gs ${g.ok ? "ok" : "bad"}">${g.ok ? "✓" : "✗"}</span>` +
      `<span>${esc(g.name)} = ${typeof g.value === "number" ? fmt(g.value) : esc(String(g.value))}` +
      (g.want !== undefined ? ` (want ${typeof g.want === "number" ? fmt(g.want) : esc(String(g.want))})` : "") +
      `</span></div>`).join("");
    const pending = (j.arm_pending || []).map(g =>
      `<div class="guardrow"><span class="gs warn">•</span>` +
      `<span class="warn">${esc(g.name)} = ${typeof g.value === "number" ? fmt(g.value) : esc(String(g.value))}` +
      (g.want !== undefined ? ` (want ${typeof g.want === "number" ? fmt(g.want) : esc(String(g.want))})` : "") +
      ` — ${esc(g.note || "auto-armed at burn (SENSE_CTRL)")}</span></div>`).join("");
    const pol = j.policy;
    const polBlock = pol ? `<div class="${pol.ok ? "ok" : "bad"}" style="margin-top:6px">` +
      `<b>placement policy: ${pol.ok ? "OK — row is in the safe burn zone" : "VIOLATION"}</b>` +
      (pol.issues || []).map(i => `<div>• ${esc(i)}</div>`).join("") + `</div>` : "";
    const pln = j.plane;
    const plnBlock = pln && (pln.fields || []).length
      ? `<div class="${pln.blocking ? "bad" : "ok"}" style="margin-top:6px">` +
        `<b>plane gate: ${pln.blocking
          ? "REFUSED — " + esc(pln.reason || "")
          : "OK — every touched plane keeps its defective units masked"}</b>` +
        `</div>` : "";
    const did = j.die_id;
    const tl2 = j.two_layout;
    const tl2Block = tl2
      ? `<div class="note" style="margin-top:6px">two-layout check ` +
        `<span class="pill warnl">The Lab · unverified here</span> — ` +
        `if RWL were 1 this word = RIR write to row ${tl2.rir_row} ` +
        `bit ${tl2.rir_bit}` +
        (tl2.rir_layout_warning
          ? `<div class="bad">⚠ RIR control-row region (rows 0–7) — ` +
            `check DEBUGCTRL before burning (burn check)</div>` : "") + `</div>` : "";
    const didBlock = did ? `<div class="${did.ok ? "ok" : "bad"}" style="margin-top:6px">` +
      `<b>identity: ${did.ok
        ? "OK — sn-" + esc(did.serial || "") + (did.checked_against
            ? " · die-ID rows 8-15 match " + esc(did.checked_against)
            : " · die-ID recorded (no prior dump to compare)")
        : "FAIL — " + esc(did.error || "")}</b></div>` : "";
    res.innerHTML =
      `<div><b class="${j.window_ok ? "ok" : "bad"}">${j.window_ok ? "SAFE TO BURN" : "REFUSED"}</b> — ` +
      `burn window ${j.window_ok ? "open" : "not open"} (verdict keys off the window checks, not EFP/WDATA_PLM)</div>` +
      `<div>row ${j.row} on <span class="mono">${esc(j.bdf || targetBdf)}</span> currently reads ` +
      `<span class="mono">${fmt(j.current)}</span> · ` +
      `rows to burn: <span class="mono">${(j.rows_to_burn || [row]).join(", ")}</span></div>` +
      plnBlock + polBlock + didBlock + tl2Block +
      `<div>purity (0→1 superset): <b class="${j.pure_0to1 ? "ok" : "bad"}">${j.pure_0to1 ? "OK" : "FAIL"}</b></div>` +
      `<div class="guardlist">${guards}</div>` +
      (pending ? `<div class="guardlist">${pending}</div>` : "") +
      (pol && !pol.ok ? "" : `<div class="note" style="margin-top:6px">${esc(j.note || "")}</div>`);
    loadLayout();   // budget may have changed
  };

  // campaign
  function showKeepPower(j) {
    const on = !!((j.stats || {}).keep_power_on);
    $("keeppower").classList.toggle("on", on);
    if (on) {
      const burned = j.stats.burned || [];
      const last = burned[burned.length - 1];
      const row = "keep_power_row" in j.stats ? j.stats.keep_power_row
        : last && typeof last === "object" ? last.row : last;
      $("keeppower-text").textContent = row !== undefined && row !== null
        ? "Row " + row + " may be half-written." : "A row may be half-written.";
      $("keeppower-text").textContent += " Don't restart or unplug this computer: the card would start up with " +
        "whatever is in that row. Scan the card, then run Check on the plan again.";
    }
  }
  function setCampaignUI(j) {
    showKeepPower(j);
    campaignRunning = !!j.running;
    // task 67 (UX66 F4): feed the queue table's Status column from the
    // server's per-record burn results (stats.burned) while/after a burn
    // campaign — re-render only when the results actually change.
    if (j.params && j.params.mode === "burn") {
      const sig = JSON.stringify((j.stats || {}).burned || []) + (j.running ? "r" : "e");
      if (sig !== burnResultsSig) {
        burnResultsSig = sig;
        burnResults = {};
        ((j.stats || {}).burned || []).forEach(b => { burnResults[b.row] = b; });
        burnPending = !!j.running;
        renderQueue();
      }
      // owner rule (2026-12-01): records leave the queue LIVE — the moment
      // the server reports VERIFY OK for that record's exact (row, value).
      // VERIFY OK is a post-write readback, so no dump confirmation wait.
    }
    // pruned on EVERY poll, not only burn-mode ones: the idle present-pass
    // also clears records whose word already sits in the dump, so a reload
    // or server reboot mid-queue can never strand finished burns.
    pruneBurnedQueue(j);
    uiDis($("gc-stop"), !j.running);
    uiDis($("gc-start"), !!j.running || !portOk || goldilocksNow);
    uiAttr($("gc-start"), "title", goldilocksNow && !j.running
      ? "card is already Goldilocks — glitching it is pointless (the "
        + "campaign would fire zero shots); burn now via Arm & burn queue"
      : "");
    // Revert is valid whenever the card sits unlocked/held — window_held
    // is an in-memory campaign EVENT that a console restart wipes, while
    // the unlocked state survives in hardware until revert/power-cycle.
    uiDis($("gc-revert"), !!j.running || !(j.window_held || goldilocksNow));
    // Flashing reboots the pico — it drops the PMBus/VRM hand-off, and a
    // Goldilocks card would lose its held window mid-flash (owner rule:
    // only flash when the card is NOT Goldilocks).
    const fb = $("gc-flash");
    if (fb) {
      if (!fb.dataset.t0) fb.dataset.t0 = fb.title;
      uiDis(fb, !!j.running || goldilocksNow);
      uiAttr(fb, "title", goldilocksNow && !j.running
        ? "card is Goldilocks — flashing reboots the pico and drops the "
          + "VRM hand-off (window lost); revert or power-cycle first"
          : fb.dataset.t0);
    }
    const st = $("gc-state");
    uiText(st, j.running ? "● running" : (j.result || (j.error ? "error" : "idle")));
    uiCls(st, "pill " + (j.running || j.result === "goldilocks" ? "okl" :
                              j.error ? "badl" : ""));
    const s = j.stats || {};
    // the goldilocks chip is the LIVE card state (loadGpus 4-check), not
    // the last campaign's stat — a console restart zeroes campaign stats
    // while the card is still Goldilocks, and "no" on an unlocked card is
    // a lie the owner already caught twice.
    // UX66 F3: window_held is a campaign EVENT ("it chose not to revert"),
    // not a live state — the chip says so and shows the LIVE window state
    // from the same windowState the Burn queue pill renders.
    const held = j.window_held
      ? `<span class="pill ${windowState.state === "OPEN" ? "okl" : "warnl"}">campaign ended holding the window — ${esc(windowPillView().t)}</span>` : "";
    uiPaint("gc-chips", $("gc-chips"),
      `<span class="pill">attempts <b>${s.attempts || 0}</b></span>` +
      `<span class="pill">valid <b>${s.valid || 0}</b></span>` +
      `<span class="pill">lost <b>${s.lost || 0}</b></span>` +
      `<span class="pill">nack <b>${s.nack || 0}</b></span>` +
      `<span class="pill">dsov=0 hits <b>${s.dsov_zero || 0}</b></span>` +
      `<span class="pill ${goldilocksNow ? "okl" : ""}">goldilocks <b>${goldilocksNow ? "YES" : "no"}</b></span>` +
      (s.burn_aborts ? `<span class="pill warnl">burn aborts <b>${s.burn_aborts}</b> ${s.burn_stop ? "(burn stopped, no more shots)" : ""}</span>` : "") +
      (s.image_verify ? `<span class="pill badl">${esc(s.image_verify)}</span>` : "") +
      held);
    const shots = (j.stats && j.stats.shots) || [];
    if (j.adc && j.adc.present) adcKnown = true;
    // task 231 FIX3: the observer is ALWAYS available — it renders from
    // data the server already has (params/stats/log), never gated on ADC
    // presence (the Dec-16 vanishing act: a bare-'v' probe demoted a real
    // ADC and the whole card hid). The ADC-dependent live scope lives
    // INSIDE it, shown only when the firmware really reports an ADC.
    uiDisp($("obs-adc-block"), adcKnown ? "" : "none");
    renderObserver(j);
    if (adcKnown && j.trace_seq && j.trace_seq !== lastTraceSeq) {
      lastTraceSeq = j.trace_seq;
      jget("/api/adc/trace").then(t => {
        drawWave(t);
        if (t && t.data && t.data.length) {
          const m = t.meta || {};
          const dt = (m.sample_ns || 640) * (m.step || 1) / 1e9;
          const n = t.data.length;
          const tend = m.t || (Date.now() / 1000 + liveSkew);
          for (let i = 0; i < n; i++)
            liveBuf.push([tend - (n - 1 - i) * dt, t.data[i]]);
          const cut = Date.now() / 1000 + liveSkew - 130;
          while (liveBuf.length && liveBuf[0][0] < cut) liveBuf.shift();
          drawLive();
        }
      }).catch(() => {});
    }
    if ((j.log || []).length) {
      const logEl = $("gc-log");
      uiText(logEl, j.log.join("\n"));
      // autoscroll only while the owner opts in — a pinned-to-bottom log
      // is unreadable mid-campaign (every 2 s poll yanked the view down)
      if ($("gc-autoscroll").checked) logEl.scrollTop = logEl.scrollHeight;
    }
    if (j.error && !j.running) uiText($("gc-log"),
      ($("gc-log").textContent + "\nERROR: " + j.error).trim());
  }
  async function pollGlitch() {
    try {
      const j = await jget("/api/glitch/status");
      const wasRunning = campaignRunning;
      setCampaignUI(j);
      // refresh the burn history when a campaign just finished, and
      // periodically while a non-empty queue idles (catches burns made
      // from another tab/session)
      if (!j.running && adcKnown && ++railTimer % 2 === 0)
        jget("/api/adc").then(a => {
          if (a && a.present && typeof a.nvvdd === "number") {
            railHist.push(a.nvvdd);
            if (railHist.length > 150) railHist.shift();
            drawRail();
          }
        }).catch(() => {});
      if (wasRunning && !j.running) loadBurnHist();
      else if (!j.running && burnQueue.length && ++histTimer % 15 === 0)
        loadBurnHist();
    } catch (e) {}
  }
  // task 51: Lab in-window single-pulse preset — fills the campaign inputs
  // ONLY (never starts a campaign). t_dip +50 us goes to the t_dip field
  // (review fix: was wrongly stuffed into delay).
  $("t51-lab-preset").onclick = () => {
    $("gc-vdip").value = 365; $("gc-tdip").value = 50;
    $("gc-pw").value = 196;   $("gc-pulses").value = 1;
    $("gc-vrestore").value = 750;
    $("t51-preset-note").textContent =
      "Lab preset filled (v_dip 365, t_dip +50, pw 196, pulses 1, v_restore 750). Start manually.";
  };
  // ---- rail scope (conditional: waveform only when the firmware reports
  // an ADC; the outcome strip works with ANY firmware)
  let lastTraceSeq = 0, railHist = [], adcKnown = false, railTimer = 0;
  function scopeLine(cv, pts, ymin, ymax, color) {
    const c = cv.getContext("2d"), W = cv.width, H = cv.height;
    c.fillStyle = "#0b0f14"; c.fillRect(0, 0, W, H);
    if (!pts || pts.length < 2) return;
    c.strokeStyle = color; c.lineWidth = 1.5; c.beginPath();
    pts.forEach((v, i) => {
      const x = i / (pts.length - 1) * (W - 2) + 1;
      const y = H - 2 - (Math.max(ymin, Math.min(ymax, v)) - ymin) /
                (ymax - ymin) * (H - 4);
      i ? c.lineTo(x, y) : c.moveTo(x, y);
    });
    c.stroke();
  }
  function drawWave(t) {
    if (!t || !t.data) return;
    const m = t.meta || {};
    $("scope-note").textContent = "last: shot " + m.shot + " · " + m.outcome +
      " · v=" + m.v + " mV · " +
      Math.round(t.data.length * (m.step || 1) * (m.sample_ns || 640) / 1000) +
      " µs window · " + Math.round(m.sample_ns || 640) + " ns/sample";
    scopeLine($("scope-wave"), t.data, 0, 900, "#4ade80");
  }
  // ---- task 231 FIX3: campaign OBSERVER — always available, built from
  // data the server ALREADY has (GLITCH params/stats/log). No new hardware,
  // no ADC dependency. Honesty laws: commanded is never styled like
  // measured; the measured line exists only from real ADC read-backs; the
  // attempt table joins the server log with stats.shots and never
  // synthesizes rows; tiles hide instead of pretending zeros are data.
  const OBS_POLL_S = 1;   // must match setInterval(pollGlitch, 1000)
  function obsElapsed(j) {
    const t0 = j.started ? Date.parse(j.started) : NaN;
    if (isNaN(t0)) return null;
    const end = j.running ? Date.now() : (j.finished ? Date.parse(j.finished) : NaN);
    if (isNaN(end)) return null;
    return Math.max(0, Math.round((end - t0) / 1000));
  }
  function renderObserver(j) {
    const s = j.stats || {}, p = j.params || {};
    const hasRun = !!(j.started || p.mode || s.attempts);
    uiText($("obs-note"), hasRun
      ? (j.running ? "campaign live" : "last run " + (j.finished || j.started))
      : "no hunt yet");
    // 1. run context strip: run id, elapsed, mode badge, live chip;
    //    honest 'finished <ts>' variant when idle.
    if (hasRun) {
      const el = obsElapsed(j);
      $("obs-strip").innerHTML =
        `<span class="pill">run <b>${esc(String(j.started || "?"))}</b></span>` +
        (el != null ? `<span class="pill">${j.running ? "elapsed" : "ran"} <b>${el}s</b></span>` : "") +
        `<span class="pill warnl" title="campaign mode">${esc(String(p.mode || "classify"))}</span>` +
        `<span class="pill okl" title="observer poll interval">● Live (${OBS_POLL_S}s)</span>` +
        (!j.running ? `<span class="pill">finished <b>${esc(String(j.finished || "?"))}</b>` +
          (j.result ? ` · ${esc(String(j.result))}` : "") + `</span>` : "");
    }
    // 2. KPI tiles — every number from real campaign data; a campaign
    //    that never ran gets ONE honest 'No hunt yet' state, not zeros.
    if (!hasRun) {
      $("obs-kpis").innerHTML = `<span class="note" id="obs-none">No hunt yet — ` +
        `start one above; every tile fills from real campaign data, nothing ` +
        `is pre-rendered as a zero.</span>`;
      paintObsBoard(null);
      return;
    }
    paintObsBoard(j);
  }
  let obsShown = null;
  huntFit("gc-scope-card", "gc-scope-card", () => paintObsBoard(obsShown));
  function paintObsBoard(j) {
    obsShown = j;
    // the same board Simple mode shows, with the technical names
    const b = j ? huntBoard(j, true, huntChartWidth("gc-scope-card")) : {tiles: "", svg: "", legend: "", table: "", points: 0};
    if (j) uiPaint("obs-kpis", $("obs-kpis"), b.tiles); else delete UI_HTML["obs-kpis"];
    uiDisp($("obs-chart-card"), b.svg ? "" : "none");
    uiPaint("obs-chart", $("obs-chart"), b.svg);
    uiPaint("obs-legend", $("obs-legend"), b.legend);
    uiDisp($("obs-table-wrap"), b.table ? "" : "none");
    uiPaint("obs-table", $("obs-table-wrap"), b.table);
    const d = $("obs-chart").dataset;
    d.obsCmd = b.points ? "1" : "0"; d.obsPts = String(b.points);
    d.obsMeasured = b.measured ? "1" : "0";
  }
  function drawRail() { scopeLine($("scope-rail"), railHist, 0, 900, "#fbbf24"); }
  jget("/api/adc").then(a => { if (a && a.present) adcKnown = true; })
                 .catch(() => {});
  // ---- live oscilloscope (streaming; scrolling, autoscale, min/max cols)
  let liveBuf = [], liveSeq = 0, liveTimer = null, liveSkew = 0;
  function drawLive() {
    const cv = $("scope-live"), c = cv.getContext("2d"), W = cv.width, H = cv.height;
    c.fillStyle = "#0b0f14"; c.fillRect(0, 0, W, H);
    const win = +$("scope-win").value, now = Date.now() / 1000 + liveSkew;
    const pts = liveBuf.filter(p => p[0] > now - win);
    c.strokeStyle = "#1f2937"; c.lineWidth = 1;
    for (let g = 1; g < 5; g++) { const y = H * g / 5;
      c.beginPath(); c.moveTo(0, y); c.lineTo(W, y); c.stroke(); }
    if (pts.length < 2) return;
    let lo = 1e9, hi = -1e9;
    for (const p of pts) { if (p[1] < lo) lo = p[1]; if (p[1] > hi) hi = p[1]; }
    if (hi - lo < 20) { const m = (hi + lo) / 2; lo = m - 10; hi = m + 10; }
    const pad = (hi - lo) * 0.1; lo = Math.max(0, lo - pad); hi += pad;
    const cols = new Array(W).fill(null);
    for (const p of pts) {
      const x = Math.floor((1 - (now - p[0]) / win) * (W - 1));
      if (x < 0 || x >= W) continue;
      const y = H - (p[1] - lo) / (hi - lo) * H;
      if (!cols[x]) cols[x] = [y, y];
      else { if (y < cols[x][0]) cols[x][0] = y; if (y > cols[x][1]) cols[x][1] = y; }
    }
    c.strokeStyle = "#4ade80"; c.lineWidth = 1.5; c.beginPath();
    let started = false;
    for (let x = 0; x < W; x++) {
      if (!cols[x]) continue;
      if (!started) { c.moveTo(x, cols[x][0]); started = true; }
      else c.lineTo(x, cols[x][0]);
      c.lineTo(x, cols[x][1]);
    }
    c.stroke();
    c.fillStyle = "#9ca3af"; c.font = "11px monospace";
    c.fillText(hi.toFixed(0) + " mV", 4, 12);
    c.fillText(lo.toFixed(0) + " mV", 4, H - 4);
    c.fillText("-" + win + " s", 4, H - 18);
    c.fillText("now", W - 28, H - 18);
  }
  async function livePoll() {
    try {
      const j = await jget("/api/adc/stream?since=" + liveSeq);
      if (typeof j.now === "number") liveSkew = j.now - Date.now() / 1000;
      if (j.samples && j.samples.length) {
        for (const p of j.samples) liveBuf.push(p);
        liveSeq = j.seq;
        const cut = Date.now() / 1000 + liveSkew - 130;
        while (liveBuf.length && liveBuf[0][0] < cut) liveBuf.shift();
      } else if (typeof j.seq === "number") liveSeq = j.seq;
      $("scope-state").textContent = j.on ? "streaming " + j.hz + " S/s"
        : (campaignRunning && adcKnown
           ? "campaign: per-shot trace feed (pick 1 s window)" : "idle");
      $("scope-start").disabled = !!j.on;
      $("scope-stop").disabled = !j.on;
      drawLive();
    } catch (e) {}
  }
  $("scope-start").onclick = async () => {
    liveBuf = []; liveSeq = 0;
    // try/catch: a rejected fetch must not strand an unhandled rejection
    // with the buttons in a half-updated state.
    try {
      const j = await jpost("/api/adc/stream_start", {hz: +$("scope-hz").value});
      if (j.error) { alert(j.error); return; }
      if (!liveTimer) liveTimer = setInterval(livePoll, 400);
      livePoll();
    } catch (e) { alert("stream start failed: " + String(e)); }
  };
  $("scope-stop").onclick = async () => {
    // ALWAYS clear the poll timer, even if the stop POST fails — otherwise
    // the 400 ms interval hammers the console forever with the stop button
    // disabled (server-side stream already dead).
    if (liveTimer) { clearInterval(liveTimer); liveTimer = null; }
    try { await jpost("/api/adc/stream_stop", {}); } catch (e) {}
    $("scope-state").textContent = "idle";
    $("scope-start").disabled = false;
    $("scope-stop").disabled = true;
  };
  setInterval(() => {
    if (liveTimer || document.getElementById("obs-adc-block").style.display !== "none")
      drawLive();
  }, 200);
  function campaignBody(mode) {
    // one builder for every campaign start (gc-start + Arm & burn queue) —
    // the burn queue campaign uses EXACTLY the visible campaign controls.
    return {bdf: targetBdf || undefined,
      adaptive: $("gc-strategy").value === "adaptive",
      min_v: +$("gc-vmin").value, max_v: +$("gc-vmax").value,
      v_dip: +$("gc-vdip").value, pulses: +$("gc-pulses").value,
      pw: +$("gc-pw").value, gap: +$("gc-gap").value, delay: +$("gc-delay").value,
      t_dip: +$("gc-tdip").value,
      v_restore: +$("gc-vrestore").value, short_pulse: $("gc-short").checked,
      cooldown_s: +$("gc-cooldown").value,
      trace: ($("gc-trace") && $("gc-trace").checked) || !!liveTimer,
      max_attempts: +$("gc-max").value, port: $("gc-port").value, mode,
      no_revert: $("gc-hold").value === "hold"};
  }
  // 227d F20 (227e F20): the native confirm(burnQueueConfirmText()) gate is
  // GONE — the irreversible-OTP consent is the DOM gate card (#burngate,
  // 227b F10): plain consequence lead + live census, internals demoted to
  // title=, in-page Cancel. burnGateFire hands a short-lived one-shot pass
  // back to this handler after the typed BURN lands.
  let burnGatePassT = 0;
  window.__burnGateClear = () => { burnGatePassT = Date.now(); };
  window.__burnGateConsume = () => { burnGatePassT = 0; };   // 227R2 U1
  window.__advGatePass = () => {
    // the typed gate was passed on the ADVANCED queue path: click the real
    // trigger — every server gate (fingerprint, arm token, Goldilocks,
    // identity) runs unchanged behind it.
    const b = (G.burnEls && G.burnEls.find(e => e.id === "bq-armburn")) || $("bq-armburn");
    if (b) { const was = b.disabled; b.disabled = false; b.click(); b.disabled = was; }
  };
  function burnQueueConfirmText(recs) {
    // 227b F10 (227e F20): the native confirm IS the irreversible-OTP gate,
    // so its body must LEAD with the plain consequence — what permanently
    // changes, how many words/rows, which pass — with the raw row list and
    // the fail-stop mechanics demoted below the summary. No "on first
    // Goldilocks?" opener, no 'record(s)' agent-plural (P1).
    // 227d F20 scope note: this text now serves ONLY the guide's typed-BURN
    // ritual (p3-verify pins the native OTP confirm on that path — "the
    // REAL irreversible-OTP confirm fired and was answered"). The ADVANCED
    // bq-armburn path no longer uses a native confirm at all: its consent
    // gate is the DOM #burngate card (p66 f20a pins confirms=0 there).
    const n = recs.length;
    return "Burn " + n + " queued record" + (n === 1 ? "" : "s") + " permanently on " +
      (targetBdf || "this card") + "?\n" +
      "This starts the glitch hunt and burns ALL " + n + " record" + (n === 1 ? "" : "s") +
      " in ONE pass the moment the card opens the safe window — OTP words that only " +
      "ever flip 0 to 1 and can NEVER be reverted.\n" +
      "Rows written: " + recs.map(r => r.row).join(", ") +
      " (blank rows in the safe zone are assigned automatically).\n" +
      "If any safety check fails, the campaign stops before any further write — " +
      "what already burned stays burned.\n" +
      "A wrong burn can permanently damage the card — no responsibility is " +
      "accepted by the developer. The BURN is final from the first word " +
      "written — no undo, at any point. Run Check queue first to have the " +
      "server " +
      "verify this exact queue.";
  }
  // queue_start refused because an earlier burn is in doubt (nothing burned):
  // say what happened; the user may continue for THIS start only.
  function burnDoubtText(j) {
    const d = j.doubt || {};
    let text;
    if (d.reason === "unverified") {
      text = "An earlier burn of row " + d.row + " was interrupted and never confirmed.";
      if (d.ts) text += " Time: " + d.ts;
    } else if (d.reason === "damaged") {
      text = "The burn log has a damaged entry, so an earlier burn may be unconfirmed.";
    } else {
      text = "The burn log cannot be read, so an earlier burn may be unconfirmed.";
    }
    text += "\nNothing has been burned now.";
    text += "\nIf you continue, the console still re-reads every row before writing it and stops if a row is not what the plan expects.";
    text += "\nContinue with this burn?";
    return text;
  }
  $("bq-armburn").onclick = async () => {
    // 227R2 U1: the typed-BURN pass is consumed at ENTRY — every guard
    // return below (browse, refused payload, missing data) burns the stamp,
    // so a second click can NEVER reach queue_start without a re-typed word.
    const __passT = burnGatePassT;
    burnGatePassT = 0;
    if (HIST) {
      // task 222 HARD-GATE (defense in depth — updateQueueCard already
      // disables the button): never burn a card the view is not showing.
      const r = $("bq-reason");
      if (r) r.textContent = "arm/burn refused: browsing a saved dump — " +
        "press Back to current first";
      if (window.__burnVerdict) window.__burnVerdict(
        {error: "arm/burn refused: browsing a saved dump — press Back to current first"});
      return;
    }
    const recs = queueRecords();
    if (!recs) {
      if (window.__burnVerdict) window.__burnVerdict(
        {error: "queue payload refused — see the on-screen notice (rows could not be assigned safely)"});
      return;
    }
    if (!__passT || Date.now() - __passT > 5000) {
      // 227R2: no fresh typed pass -> RE-OPEN the consent card (never a
      // bare refusal that invites a blind second click).
      window.__burnGateOrigin = "advanced";
      openBurnGate();
      return;
    }
    if (window.__guideArmTick && !confirm(burnQueueConfirmText(recs))) return;
    // 227d F20: the native OTP confirm fires ONLY inside the guide's
    // typed-BURN ritual (__guideArmTick marks that click — p3 pins it);
    // the advanced path's consent already happened on the DOM card.
    const body = campaignBody("burn");
    body.records = recs;
    body.dump = HIST ? HIST.dir : "";   // identity gate source = the shown dump
    let j = await jpost("/api/burn/queue_start", body);
    let declined = false;
    if (j.error && j.journal_uncertain) {
      declined = !confirm(burnDoubtText(j));
      if (!declined) j = await jpost("/api/burn/queue_start", Object.assign({}, body, {ack_uncertain: true}));
    }
    if (window.__burnVerdict) window.__burnVerdict(j);   // P3 guide observer
    if (j.error) { if (!declined) alert(j.error); return; }
    $("bq-reason").textContent = "burn campaign started — " + j.records +
      " record(s), arm token " + j.token_ttl + " s (consumed at start)";
    armToken = j.token; armExpiry = Date.now() + j.token_ttl * 1000;
    updateQueueCard();
    pollGlitch();
  };
  $("gc-start").onclick = async () => {
    // task 68 (owner verdict on UX66 F2): the campaign card starts classify
    // campaigns only — burning happens EXCLUSIVELY through "Arm & burn
    // queue" on the Burn queue card (the standalone /api/burn endpoint
    // remains for API/recovery use, not as a page trigger).
    const body = campaignBody("classify");
    if (!confirm("Start glitch campaign?\n" +
        "the pico on port " + $("gc-port").value + " dips NVVDD on " +
        (targetBdf || "the configured BDF") + " to " + body.v_dip + " mV — " +
        "each attempt reboots the GPU.")) return;
    const j = await jpost("/api/glitch/start", body);
    if (j.error) alert(j.error);
    pollGlitch();
  };
  // task 67 (UX66 F1/F2): the one-action burn path — arm gate + burn
  // campaign start in ONE server request (POST /api/burn/queue_start), so
  // the 120 s arm-token TTL race across panels cannot happen. 227d F20:
  // the irreversible-OTP gate is now the DOM card — the handler lives above
  // (bq-armburn onclick -> #burngate), this comment keeps the endpoint note.
  // task 67 (UX66 F5-lite): per-record pre-flight over the EXISTING
  // read-only preview endpoint — the queue, not the payload, gets checked.
  $("bq-check").onclick = () => { runCheckQueue(); };
  async function runCheckQueue() {
    // PREVIEW GATE (proven-tool discipline): ONE server call validates the
    // whole queue read-only — burn order, per-kind placement policy, RCHK
    // repair-array gate, live row values, unburnable deltas, last-wins
    // collisions. A PASS unlocks Arm & burn for THIS EXACT queue (5 min);
    // any queue edit re-locks it. queue_start refuses without it.
    const recs = queueRecords();
    if (!recs) return {error: "queue payload refused — see the on-screen notice (rows could not be assigned safely)"};
    const btn = $("bq-check");
    btn.disabled = true;
    // 227d F23 (227e F23): busy affordance — relabel synchronously BEFORE
    // the await (226b busy-vocab discipline); the only guaranteed-visible
    // busy window is the click->await gap. Original label restored below.
    const checkLabel = btn.textContent;
    btn.textContent = "checking…";
    // try/finally: a rejected fetch (server down / non-JSON 500) must not
    // leave the button permanently disabled — the wedge was unrecoverable
    // without a page reload.
    try {
      const j = await jpost("/api/burn/check_queue",
                            {records: recs, bdf: targetBdf});
      if (j.error) {
        checkFp = null; G.armRes = null;
        for (const r of recs)
          queueVerdicts[r.row + ":" + r.value] = "error: " + j.error;
        note("check queue: " + j.error, "bad");
      } else {
        checkFp = j.fingerprint; checkAt = Date.now();
        checkFreshMin = Math.max(1, Math.round((j.fresh_s || 300) / 60));
        for (const r of j.rows)
          queueVerdicts[r.row + ":" + r.target] =
            (r.already ? "already burned — no-op" : "OK") +
            " · " + r.kind + " · delta 0x" + (r.delta >>> 0).toString(16);
        note(`check queue PASSED — ${j.count} record(s). Arm & burn is ` +
             `unlocked for THIS exact queue for ${j.fresh_s / 60} min; any ` +
             `queue change requires a re-check`, "okl");
      }
      renderQueue();
      return j;
    } catch (e) {
      checkFp = null; G.armRes = null;
      note("check queue: " + String(e), "bad");
      return {error: String(e)};
    } finally {
      btn.disabled = false;
      btn.textContent = checkLabel;   // 227d F23: restore the original label
      updateQueueCard();   // owner: re-evaluate Arm & burn after green verdicts
    }
  }
  $("gc-stop").onclick = () => jpost("/api/glitch/stop", {});  // stop reverts the VRM; the fuse-block latch is NOT cleared — the window pill shows the live truth
  $("gc-revert").onclick = async () => {
    if (!confirm("Revert VRM now — hand PMBus control back (PWM-VID restored)?\n\n" +
                 "NOTE: this does NOT clear the latched fuse-block state. " +
                 "DSOV/CRC/PRIV keep reading flipped until a COLD BOOT, so the " +
                 "Goldilocks pill and burn window may stay OPEN and burns still " +
                 "land. What revert closes is firing further glitch shots " +
                 "without re-unlock. The live pill/window is the truth.")) return;
    const j = await jpost("/api/revert", {port: $("gc-port").value});
    if (j.error) alert(j.error);
    pollGlitch();
  };
  setInterval(pollGlitch, 1000);
  pollGlitch();
  normalizeQueue();  // a queue restored from localStorage may predate the
                     // order fix — re-establish PLM→FF→IFF before anything
                     // reads it (check, arm, preview rows).
  loadBurnHist();   // journal-verified burns prune the restored queue on boot

  // ---------- VBIOS flash card (task 70) ----------
  // Post-DEVID flash phase beside the burn queue. nvflash requires the
  // nvidia kernel MODULES UNLOADED — device-unbound alone is not enough
  // (owner, 2026-11-27). The ROM picker is a file-picker popup over
  // /api/vbios/browse; a verified backup is always saved before a flash.
  let vbRom = null;            // selected {path,size,md5}
  let vbNvLoaded = [];         // loaded nvidia modules (nvflash needs none)
  let vbDriverBound = null;    // last known bound driver (null = none)
  function vbWarn(msg, cls) {
    const el = $("vb-warn"); uiText(el, msg);
    uiCls(el, "note " + (cls || ""));
  }
  function vbGate() {
    const reason = !vbRom ? "choose a ROM first"
      : vbNvLoaded.length ? "modules loaded: " + vbNvLoaded.join(", ") +
          " — nvflash requires them unloaded (unload below)"
      : vbDriverBound ? "driver '" + vbDriverBound + "' bound — unload it first"
      : campaignRunning ? "campaign running — card busy"
      : "";
    const f = $("vb-flash");
    uiDis(f, !!reason);
    uiAttr(f, "title", reason || "backup (if not fresh) → nvflash --auto --overridesub " +
      vbRom.path + (vbGpu() ? " @ " + vbGpu() : ""));
    uiDisp($("vb-unload"), (vbNvLoaded.length || vbDriverBound) ? "" : "none");
    if (burnQueue.length) {   // warn, never refuse: flash is a separate phase
      uiAttr($("vb-flash"), "title", (f.title ? f.title + " · " : "") +
        "note: burn queue holds " + burnQueue.length + " record(s) — flashing does not burn fuses");
    }
  }
  const vbGpu = () => $("vb-gpu").value ||
    localStorage.getItem("ga100.bdf") || "";
  async function vbRefresh() {
    try {
      // GPU picker: same card set the burn workspace lists; selection is
      // the console-wide one (localStorage ga100.bdf) so the whole page
      // always acts on ONE card.
      try {
        const gj = await jget("/api/gpus");
        const sel = $("vb-gpu");
        const gpus = gj.gpus || [];
        const sig = gpus.map(g => g.bdf).join();
        if (sel.dataset.sig !== sig) {
          sel.dataset.sig = sig;
          const prev = vbGpu();
          sel.innerHTML = gpus.map(g =>
            `<option value="${esc(g.bdf)}">${esc(g.bdf)} — ` +
            `${esc(g.serial || "no serial")}${g.bdf === gj.default ? " (default)" : ""}</option>`
          ).join("") || `<option value="">no GA100 found</option>`;
          if (gpus.some(g => g.bdf === prev)) sel.value = prev;
        }
      } catch (e) {}
      const j = await jget("/api/vbios/list" +
                           (vbGpu() ? "?bdf=" + encodeURIComponent(vbGpu())
                                    : ""));
      vbDriverBound = (j.driver && j.driver.bound) || null;
      vbNvLoaded = (j.driver && j.driver.loaded) || [];
      const dp = $("vb-driver");
      uiText(dp, (vbNvLoaded.length || vbDriverBound)
        ? "modules: " + (vbNvLoaded.join(", ") || vbDriverBound) +
          " — flash refused"
        : "nvidia modules unloaded — flash allowed");
      uiCls(dp, "pill " +
        ((vbNvLoaded.length || vbDriverBound) ? "badl" : "okl"));
      const nv = j.nvflash || {};
      const np = $("vb-nvflash");
      uiText(np, nv.found
        ? "nvflash: " + nv.path + (nv.version ? " · " + nv.version : "")
        : "nvflash: NOT FOUND — flash disabled");
      uiCls(np, "pill " + (nv.found ? "okl" : "badl"));
      const b = (j.backups || [])[0];
      uiText($("vb-backupinfo"), b
        ? "latest backup: " + b.name + " · md5 " + b.md5 + " · " + b.when +
          " (a backup newer than 24 h for this serial counts as fresh — a flash reuses it)"
        : "no VBIOS backup saved yet — a flash saves and verifies one first");
      vbGate();
    } catch (e) {}
  }
  function vbModal() {
    let m = $("vb-modal");
    if (m) return m;
    m = document.createElement("div");
    m.id = "vb-modal";
    m.style.cssText = "position:fixed;inset:0;background:rgba(0,0,0,.65);" +
      "display:none;z-index:99;align-items:center;justify-content:center";
    m.innerHTML = `<div class="card" style="width:min(720px,92vw);max-height:80vh;display:flex;flex-direction:column;margin:0">
      <div class="frow" style="align-items:center">
        <b id="vb-mtitle">Choose ROM</b>
        <span class="note" id="vb-bdir" style="flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap"></span>
        <button class="btn" id="vb-bup">↑ parent</button>
        <button class="btn" id="vb-bclose">✕ close</button>
      </div>
      <div id="vb-blist" style="overflow:auto;max-height:60vh;margin-top:8px"></div>
      <div class="frow" id="vb-savebar" style="display:none;margin-top:10px;align-items:center">
        <input type="text" id="vb-savefn" placeholder="filename — default <serial>-<stamp>.rom" style="flex:1">
        <button class="btn go" id="vb-savego">💾 Save VBIOS here</button>
      </div></div>`;
    m.onclick = (ev) => { if (ev.target === m) m.style.display = "none"; };
    document.body.appendChild(m);
    m.querySelector("#vb-bclose").onclick = () => { m.style.display = "none"; };
    return m;
  }
  async function vbBrowse(dir, save) {
    const m = vbModal();
    m.style.display = "flex";
    $("vb-mtitle").textContent = save ? "Save VBIOS — pick the folder" : "Choose ROM";
    $("vb-savebar").style.display = save ? "flex" : "none";
    const j = await jget("/api/vbios/browse" +
                         (dir ? "?dir=" + encodeURIComponent(dir) : ""));
    $("vb-bdir").textContent = j.dir || j.error || "";
    $("vb-bup").disabled = !j.parent;
    if (j.parent) $("vb-bup").onclick = () => vbBrowse(j.parent, save);
    const rows = [];
    if (j.error) rows.push(`<div class="note">${esc(j.error)}</div>`);
    for (const d of (j.dirs || []))
      rows.push(`<div class="dumptrow" data-bdir="${esc(d)}">📁 ${esc(d)}/</div>`);
    if (!save)
      for (const r of (j.roms || []))
        rows.push(`<div class="dumptrow mono" data-brom="${esc(r.path)}" ` +
          `data-bsize="${r.size}" data-bmd5="${esc(r.md5)}">💾 ${esc(r.name)} ` +
          `<span class="note">${r.size} B · md5 ${esc(r.md5)}</span></div>`);
    const list = $("vb-blist");
    list.innerHTML = rows.join("") ||
      (save ? `<div class="note">no subdirectories here — save into this folder:</div>`
            : `<div class="note">no subdirectories, no *.rom files here</div>`);
    list.querySelectorAll("[data-bdir]").forEach(
      el => el.onclick = () => vbBrowse(j.dir + "/" + el.dataset.bdir, save));
    list.querySelectorAll("[data-brom]").forEach(el => el.onclick = () => {
      vbRom = {path: el.dataset.brom, size: +el.dataset.bsize,
               md5: el.dataset.bmd5};
      $("vb-rom").innerHTML = `<b>${esc(vbRom.path)}</b> · ${vbRom.size} B · ` +
        `md5 ${esc(vbRom.md5)}`;
      m.style.display = "none";
      vbGate();
    });
    if (save) $("vb-savego").onclick = async () => {
      const btn = $("vb-savego");
      btn.disabled = true;
      flashSay("vb-log", "saving current VBIOS (nvflash --save)…");
      try {
        const j2 = await jpost("/api/vbios/backup",
                               {dir: j.dir, filename: $("vb-savefn").value.trim(),
                                bdf: vbGpu()});
        flashDone("vb-log", "", backupDone(j2, "VBIOS"));
        vbWarn(j2.error ? "backup FAILED: " + j2.error : "", j2.error ? "warn" : "");
        if (!j2.error) m.style.display = "none";
        vbRefresh();
      } finally { btn.disabled = false; }
    };
  }
  $("vb-pick").onclick = () => vbBrowse("", false);
  $("vb-gpu").onchange = () => {
    localStorage.setItem("ga100.bdf", $("vb-gpu").value);  // console-wide
    vbRefresh();
  };
  $("vb-refresh").onclick = vbRefresh;
  $("vb-unload").onclick = async () => {
    flashSay("vb-log", "unloading nvidia stack…");
    const j = await drvUnload();
    flashSay("vb-log", (j.log || [j.error || "done"]).join("\n") +
      (j.note ? "\n" + j.note : ""));
    vbRefresh();
    renderDrivers();
  };
  function vbSavefnDefault() {   // fresh dialog: empty filename = server
    const m = vbModal();         // default <serial>-<stamp>.rom
    m.querySelector("#vb-savefn").value = "";
  }
  $("vb-backup").onclick = () => { vbSavefnDefault(); vbBrowse("", true); };
  $("vb-flash").onclick = async () => {
    if (!vbRom) return;
    const q = burnQueue.length
      ? `\nNOTE: the burn queue holds ${burnQueue.length} record(s) — ` +
        `flashing does NOT burn fuses.`
      : "";
    if (!confirm(`Flash ${vbRom.path} into ${vbGpu() || "the default GPU"} ` +
      `with nvflash --auto --overridesub?\n\n` +
      `This rewrites the SPI VBIOS — irreversible-ish (a bad flash needs a\n` +
      `recovery boot). The subsystem-ID mismatch on a rebranded card is\n` +
      `EXPECTED and allowed via --overridesub; --auto runs nvflash without\n` +
      `prompts.\n` +
      `A fresh backup is saved and verified first — the flash REFUSES if that\n` +
      `fails. The card may need a COLD BOOT (PSU off) to attach afterwards.${q}`)) return;
    const btn = $("vb-flash"); btn.disabled = true;
    window.__vbStarted = true; flashWatch();
    flashSay("vb-log", "Flashing. Do not turn the computer off.");
    try {
      const j = await jpost("/api/vbios/flash",
                            {rom: vbRom.path, confirm: true,
                             protectoff: $("vb-protectoff").checked});
      if (window.__vbVerdict) window.__vbVerdict(j);   // P4b guide observer
      flashDone("vb-log", "vbios", vbiosDone(j, vbRom.path));
      vbWarn("");
    } catch (e) {
      const m = "The connection to the console was lost, so the result is not known. Do not turn the computer off; reload this page to see it.";
      vbWarn(m, "warn"); if (window.__vbVerdict) window.__vbVerdict({error: m});
    } finally { vbRefresh(); }
  };
  vbRefresh();
  setInterval(() => { if (!document.hidden) vbRefresh(); }, 5000);

  // ---------- InfoROM flash card ----------
  // nvflash --saveinfo / --flashinforom. Same module-unloaded guard as
  // the VBIOS card; the backend additionally gates on the image-vs-card
  // device id and (with patch ids) applies the proven 2-byte identity
  // patch to a copy. ok REQUIRES a byte-identical readback — the UI
  // shows exactly what was flashed and what came back.
  let irFile = null;           // selected {path,size,md5}
  let irNvLoaded = [];
  let irDriverBound = null;
  function irWarn(msg, cls) {
    const el = $("ir-warn"); uiText(el, msg);
    uiCls(el, "note " + (cls || ""));
  }
  function irGate() {
    const reason = !irFile ? "choose a .ifr first"
      : irNvLoaded.length ? "modules loaded: " + irNvLoaded.join(", ") +
          " — nvflash requires them unloaded (unload below)"
      : irDriverBound ? "driver '" + irDriverBound + "' bound — unload it first"
      : campaignRunning ? "campaign running — card busy"
      : "";
    const f = $("ir-flash");
    uiDis(f, !!reason);
    uiAttr(f, "title", reason || "backup → nvflash --auto --noconfirm --flashinforom " +
      irFile.path + (irGpu() ? " @ " + irGpu() : "") +
      " → byte-identical readback check");
    uiDisp($("ir-unload"), (irNvLoaded.length || irDriverBound) ? "" : "none");
  }
  const irGpu = () => $("ir-gpu").value ||
    localStorage.getItem("ga100.bdf") || "";
  async function irRefresh() {
    try {
      try {
        const gj = await jget("/api/gpus");
        const sel = $("ir-gpu");
        const gpus = gj.gpus || [];
        const sig = gpus.map(g => g.bdf).join();
        if (sel.dataset.sig !== sig) {
          sel.dataset.sig = sig;
          const prev = irGpu();
          sel.innerHTML = gpus.map(g =>
            `<option value="${esc(g.bdf)}">${esc(g.bdf)} — ` +
            `${esc(g.serial || "no serial")}${g.bdf === gj.default ? " (default)" : ""}</option>`
          ).join("") || `<option value="">no GA100 found</option>`;
          if (gpus.some(g => g.bdf === prev)) sel.value = prev;
        }
      } catch (e) {}
      const j = await jget("/api/inforom/list" +
                           (irGpu() ? "?bdf=" + encodeURIComponent(irGpu())
                                    : ""));
      irDriverBound = (j.driver && j.driver.bound) || null;
      irNvLoaded = (j.driver && j.driver.loaded) || [];
      const dp = $("ir-driver");
      uiText(dp, (irNvLoaded.length || irDriverBound)
        ? "modules: " + (irNvLoaded.join(", ") || irDriverBound) +
          " — flash refused"
        : "nvidia modules unloaded — flash allowed");
      uiCls(dp, "pill " +
        ((irNvLoaded.length || irDriverBound) ? "badl" : "okl"));
      const nv = j.nvflash || {};
      const np = $("ir-nvflash");
      uiText(np, nv.found
        ? "nvflash: " + nv.path + (nv.version ? " · " + nv.version : "")
        : "nvflash: NOT FOUND — flash disabled");
      uiCls(np, "pill " + (nv.found ? "okl" : "badl"));
      const c = j.card || {};
      const ip = $("ir-ids");
      uiText(ip, "card: " + (c.device || "?") + " · subsys " +
        (c.subsystem || "?") + " — image mismatch needs 'patch ids'");
      uiCls(ip, "pill");
      const b = (j.backups || [])[0];
      uiText($("ir-backupinfo"), b
        ? "latest InfoROM backup: " + b.name + " · md5 " + b.md5 + " · " + b.when +
          " (every flash saves a fresh backup first and readback-verifies after)"
        : "no InfoROM backup saved yet — a flash saves, verifies and readbacks around the write");
      irGate();
    } catch (e) {}
  }
  function irModal() {
    let m = $("ir-modal");
    if (m) return m;
    m = document.createElement("div");
    m.id = "ir-modal";
    m.style.cssText = "position:fixed;inset:0;background:rgba(0,0,0,.65);" +
      "display:none;z-index:99;align-items:center;justify-content:center";
    m.innerHTML = `<div class="card" style="width:min(720px,92vw);max-height:80vh;display:flex;flex-direction:column;margin:0">
      <div class="frow" style="align-items:center">
        <b id="ir-mtitle">Choose InfoROM (.ifr)</b>
        <span class="note" id="ir-bdir" style="flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap"></span>
        <button class="btn" id="ir-bdefault" style="display:none" title="leave the backup dir empty — the console state dir /inforom-backups is used">use console default</button>
        <button class="btn" id="ir-bseldir" style="display:none">✔ select this dir</button>
        <button class="btn" id="ir-bup">↑ parent</button>
        <button class="btn" id="ir-bclose">✕ close</button>
      </div>
      <div id="ir-blist" style="overflow:auto;max-height:60vh;margin-top:8px"></div></div>`;
    m.onclick = (ev) => { if (ev.target === m) m.style.display = "none"; };
    document.body.appendChild(m);
    m.querySelector("#ir-bclose").onclick = () => { m.style.display = "none"; };
    return m;
  }
  // irBrowse doubles as a DIRECTORY picker (mode "dir"): the ECC backup
  // dir must be browsed, not typed — a mistyped path silently scatters
  // backups (owner: selector, not an input field). In dir mode only
  // subdirectories are selectable and the header gains "select this dir".
  async function irBrowse(dir, mode, onpickdir) {
    const dirmode = mode === "dir";
    const m = irModal();
    m.style.display = "flex";
    const j = await jget("/api/inforom/browse" +
                         (dir ? "?dir=" + encodeURIComponent(dir) : ""));
    $("ir-mtitle").textContent = dirmode ? "Choose backup directory"
                                         : "Choose InfoROM (.ifr)";
    $("ir-bdir").textContent = j.dir || j.error || "";
    $("ir-bup").disabled = !j.parent;
    if (j.parent) $("ir-bup").onclick = () => irBrowse(j.parent, mode, onpickdir);
    $("ir-bseldir").style.display = dirmode ? "" : "none";
    $("ir-bdefault").style.display = dirmode ? "" : "none";
    $("ir-bseldir").onclick = () => {
      m.style.display = "none";
      if (onpickdir) onpickdir(j.dir || "");
    };
    $("ir-bdefault").onclick = () => {
      m.style.display = "none";
      if (onpickdir) onpickdir("");
    };
    const rows = [];
    if (j.error) rows.push(`<div class="note">${esc(j.error)}</div>`);
    for (const d of (j.dirs || []))
      rows.push(`<div class="dumptrow" data-bdir="${esc(d)}">📁 ${esc(d)}/</div>`);
    if (!dirmode)
      for (const r of (j.ifrs || []))
        rows.push(`<div class="dumptrow mono" data-bifr="${esc(r.path)}" ` +
          `data-bsize="${r.size}" data-bmd5="${esc(r.md5)}">💾 ${esc(r.name)} ` +
          `<span class="note">${r.size} B · md5 ${esc(r.md5)}</span></div>`);
    const list = $("ir-blist");
    list.innerHTML = rows.join("") ||
      (dirmode ? `<div class="note">no subdirectories here — "select this dir" picks the current one</div>`
               : `<div class="note">no subdirectories, no *.ifr files here</div>`);
    list.querySelectorAll("[data-bdir]").forEach(
      el => el.onclick = () => irBrowse(j.dir + "/" + el.dataset.bdir, mode, onpickdir));
    list.querySelectorAll("[data-bifr]").forEach(el => el.onclick = () => {
      irFile = {path: el.dataset.bifr, size: +el.dataset.bsize,
                md5: el.dataset.bmd5};
      $("ir-file").innerHTML = `<b>${esc(irFile.path)}</b> · ${irFile.size} B · ` +
        `md5 ${esc(irFile.md5)}`;
      m.style.display = "none";
      irGate();
    });
  }
  $("ir-pick").onclick = () => irBrowse("");
  $("ir-gpu").onchange = () => {
    localStorage.setItem("ga100.bdf", $("ir-gpu").value);  // console-wide
    irRefresh();
  };
  $("ir-refresh").onclick = irRefresh;
  $("ir-unload").onclick = async () => {
    flashSay("ir-log", "unloading nvidia stack…");
    const j = await drvUnload();
    flashSay("ir-log", (j.log || [j.error || "done"]).join("\n") +
      (j.note ? "\n" + j.note : ""));
    irRefresh();
    renderDrivers();
  };
  $("ir-backup").onclick = async () => {
    flashSay("ir-log", "saving current InfoROM (nvflash --saveinfo)…");
    const j = await jpost("/api/inforom/backup", {bdf: irGpu()});
    flashDone("ir-log", "", backupDone(j, "InfoROM"));
    irWarn(j.error ? "backup FAILED: " + j.error : "", j.error ? "warn" : "");
    irRefresh();
  };
  $("ir-flash").onclick = async () => {
    if (!irFile) return;
    const patch = $("ir-patchids").checked;
    if (!confirm(`Flash InfoROM ${irFile.path} into ${irGpu() || "the default GPU"}\n\n` +
      `This rewrites the InfoROM — NEAR-IRREVERSIBLE (no second bank).\n` +
      `A fresh backup is saved first; after the write the InfoROM is read\n` +
      `back and must be BYTE-IDENTICAL or the result is reported FAILED.\n` +
      (patch ? `\n'patch ids' is ON: on a device-id mismatch the proven\n` +
      `2-byte identity patch (byte 136 + u16 @140 from sysfs) is applied\n` +
      `to a COPY and that copy is flashed.\n`
             : `\n'patch ids' is OFF: a device-id mismatch REFUSES the flash.\n`) +
      `\nRestart the computer afterwards so the driver uses the new InfoROM.`)) return;
    const btn = $("ir-flash"); btn.disabled = true;
    flashWatch(); flashSay("ir-log", "Flashing. Do not turn the computer off.");
    try {
      const j = await jpost("/api/inforom/flash",
                            {file: irFile.path, confirm: true,
                             patch_ids: patch, bdf: irGpu()});
      const v = j.verify || {}, differs = !j.ok && v.readback && !v.identical;
      flashDone("ir-log", "inforom", {ok: j.ok,
        title: j.ok ? "The InfoROM was written and checked" : differs ? "The card does not hold the file you flashed" : "The InfoROM flash failed",
        text: j.ok ? "The card reads back exactly what you flashed. Restart the computer so the driver uses it."
          : differs ? "The flash tool finished, but the InfoROM read back from the card is different. Do not rely on its success message. Compare the two files before you write again."
          : (j.error || "The flash tool reported a failure. Read its output before you try again."),
        facts: [["File", j.flashed_file || irFile.path, 1], ["Read back", v.readback ? (v.identical ? "Identical to the file" : "Different from the file") : ""],
          ["Read-back file", v.readback, 1], ["Backup", j.backup && j.backup.path, 1], ["Note", j.note]],
        raw: (j.output_tail || "") + pvRaw(j.post_verify)});
      irWarn("");
    } finally { irRefresh(); }
  };
  // The ECC patch backup dir is PICKED through the directory browser, not
  // typed (owner rule) — a mistyped path silently scatters backups.
  $("ir-ecc").onclick = () => {
    irBrowse(localStorage.getItem("ga100.eccdir") || "", "dir", (bdir) => {
      localStorage.setItem("ga100.eccdir", bdir);
      runEccPatch(bdir);
    });
  };
  // ONE confirm-message builder: runEccPatch and the P4b guide stage both
  // call it — byte-identical dialog copy by design, never a diverging copy
  function eccConfirmMsg(target, bdir) {
    return `Patch InfoROM on ${target || "the default GPU"} with\n` +
      `gpu-unlock patch_inforom.py apply --enable-ecc\n\n` +
      `Backups go to: ${bdir || "console default (state dir /inforom-backups)"}\n\n` +
      `A --dry-run (backup + patch, no write) runs FIRST and the apply\n` +
      `aborts if it fails. ECC activates at the next restart of the computer,\n` +
      `verify after with nvidia-smi -q -d ECC.\n\nProceed?`;
  }
  window.__guideEccConfirm = eccConfirmMsg;
  async function runEccPatch(bdir) {
    if (!confirm(eccConfirmMsg(irGpu(), bdir))) return;
    const btn = $("ir-ecc"); btn.disabled = true;
    flashWatch(); flashSay("ir-log", "Test run first, then the write. Do not turn the computer off.");
    try {
      const j = await jpost("/api/inforom/ecc",
                            {bdf: irGpu(), backup_dir: bdir, confirm: true});
      flashDone("ir-log", "ecc", eccDone(j));
      irWarn("");
    } finally { btn.disabled = false; }
  }
  function eccResetMsg(target) {
    return `Reset the ECC error counters on ${target}?\n\n` +
      `This only clears the count. It does not repair anything, and it erases the card's error history. If the errors were real, they will come back.\n\n` +
      `The console writes the InfoROM twice: first without the ECC record, then with an empty one. The InfoROM has no second copy, and a bad write is very hard to repair. A full backup is saved first and both writes are read back.\n\n` +
      `Do not cut the power. Restart the computer afterwards.`;
  }
  $("ir-eccreset").onclick = async () => {
    const btn = $("ir-eccreset"); btn.disabled = true;
    const route = "/api/inforom/ecc_reset";
    try {
      const j = await jpost(route, {bdf: irGpu(), dry_run: true});
      if (j.error) { irWarn(j.error, "warn"); return; }
      if (!confirm(eccResetMsg(irGpu()))) return;
      flashWatch(); flashSay("ir-log", "Resetting the ECC error counters. Do not turn the computer off.");
      const r = await jpost(route, {bdf: irGpu(), confirm: true, patch_ids: $("ir-patchids").checked});
      flashDone("ir-log", "", {ok: r.ok, title: r.ok ? "The ECC error counters are reset" : "The ECC error counters were not reset",
        text: r.ok ? r.note : (r.error || "Read the output of the tool before you try again."),
        facts: [...(r.steps || []).map(x => [x.name, x.ok ? "Written and read back" : "Failed"]), ["Backup", r.original, 1]],
        raw: r.output || r.output_tail});
      irWarn("");
    } finally { btn.disabled = false; irRefresh(); }
  };
  irRefresh();
  setInterval(() => { if (!document.hidden) irRefresh(); }, 5000);

  // ---------- Drivers pane ----------
  $("tab-drivers").innerHTML = `
    <div class="card"><div class="bhead"><div><div class="bname">NVIDIA driver</div><div class="note" id="drv-sum">Loading…</div></div>
      <div class="bacts"><button class="btn go" type="button" id="drv-load">Load nvidia</button><button class="btn danger" type="button" id="drv-unload">Unload nvidia stack</button></div></div>
      <div id="drv-log" class="logbox" role="status"></div></div>
    <div class="tiles" id="drv-cards"></div>
    <div class="card" style="margin-top:12px"><h3>Memory window (BAR1)</h3>
      <div class="note">A card with the A100 VBIOS asks for up to 128 GB of address space at every power-on. If this computer has less room, the card gets no window and the driver cannot use it.</div>
      <div id="drv-window" style="margin-top:10px"></div></div>
    <div class="card" style="margin-top:12px"><h3>Blacklist</h3>
      <div class="actrow"><div class="note">The blacklist stops the driver from loading by itself at startup. Use it while you hunt and burn, because the driver must stay unloaded then. You can still load the driver here.</div>
        <div class="mbtnrow"><button class="btn danger" type="button" id="drv-blacklist">Blacklist nvidia + nouveau</button><button class="btn" type="button" id="drv-unblacklist">Remove blacklist</button></div></div>
      <div class="note" id="drv-other" style="margin-top:10px"></div></div>`;
  delete UI_HTML["drv-window"]; winPaint();
  $("tab-drivers").addEventListener("click", ev => {
    const b = ev.target.closest("[data-gact]"), op = b && {winfix: "fix", winon: "startup_on", winoff: "startup_off"}[b.dataset.gact];
    if (op) winDo(op);
  });
  setInterval(() => { if (!document.hidden && !document.body.classList.contains("mode-simple")) winPoll(); }, 5000); winPoll();

  function twoStep(btn, label, fn) {   // click -> "confirm?" -> run
    btn.onclick = () => {
      if (btn.dataset.armed) { btn.textContent = label; delete btn.dataset.armed;
        btn.classList.remove("on"); fn(); return; }
      btn.dataset.armed = "1"; btn.classList.add("on"); btn.textContent = "confirm?";
      setTimeout(() => { if (btn.dataset.armed) { btn.textContent = label;
        delete btn.dataset.armed; btn.classList.remove("on"); } }, 4000);
    };
  }
  async function renderDrivers() {
    try {
      const j = await jget("/api/driver");
      const mods = j.loaded || [], on = mods.includes("nvidia"), other = j.other_modprobe_d || [];
      const card = (k, v, t, cls) => `<div class="card"><h3>${k}</h3><div class="bbig ${cls || ""}">${v}</div><div class="bcap"><span>${t}</span></div></div>`;
      uiText($("drv-sum"), on ? "Loaded. Unload it before you hunt or burn." : "Not loaded. Load it to use the card.");
      uiPaint("drv-cards", $("drv-cards"),
        card("Driver", on ? "Loaded" : "Not loaded", j.bound ? `card in use by ${esc(j.bound)}` : "not attached to the card", on ? "ok" : "") +
        card("Version", esc(j.version || "—"), "NVIDIA driver") +
        card("Blacklist", j.blacklist_active ? "Active" : "Inactive", j.blacklist_active ? "the driver does not load at startup" : "not blocked by this console", j.blacklist_active ? "warn" : "") +
        card("Modules", String(mods.length), esc(mods.join(", ") || "none loaded")));
      uiText($("drv-other"), other.length ? `Other driver settings on this computer: ${other.join(", ")}` : "");
    } catch (e) {}
  }
  twoStep($("drv-unload"), "Unload nvidia stack", async () => {
    const j = await drvUnload();
    drvSay(j);
    renderDrivers();
  });
  twoStep($("drv-blacklist"), "Blacklist nvidia + nouveau", async () => {
    $("drv-log").textContent = "Updating the startup files. This can take a few minutes. Do not restart the computer yet.";
    const j = await jpost("/api/driver/op", {op: "blacklist", confirm: true});
    $("drv-log").textContent = j.note || j.error || "done";
    renderDrivers();
  });
  function drvSay(j) { $("drv-log").textContent = [j.error].concat(j.log || []).filter(Boolean).join("\n") || "Done."; }
  $("drv-load").onclick = async () => {
    $("drv-log").textContent = "Loading the driver. This can take a minute.";
    const j = await jpost("/api/driver/op", {op: "load"});
    drvSay(j);
    renderDrivers();
  };
  $("drv-unblacklist").onclick = async () => {
    $("drv-log").textContent = "Updating the startup files. This can take a few minutes. Do not restart the computer yet.";
    const j = await jpost("/api/driver/op", {op: "unblacklist"});
    $("drv-log").textContent = j.note || j.error || "done";
    renderDrivers();
  };
  $("tabbtn-drivers").addEventListener("click", renderDrivers);
  $("coldbootbtn").onclick = () => coldReboot();
  // ---- feature inventory: read-only decode of the fuse array ----
  const INV_STATUS = {
    available: ["available", "ok"],
    blocked:   ["blocked", "bad"],
    "at-target": ["at target", ""],
  };
  async function loadInventory() {
    const wrap = $("invwrap"), meta = $("invmeta");
    $("invbtn").disabled = true;
    wrap.innerHTML = '<span class="note">reading the full fuse array (two passes)…</span>';
    let j;
    try { j = await jget("/api/inventory"); }
    catch (e) { wrap.innerHTML = '<span class="bad">inventory request failed</span>'; $("invbtn").disabled = false; return; }
    $("invbtn").disabled = false;
    if (j.error) { wrap.innerHTML = `<span class="bad">${esc(j.error)}</span>`; meta.textContent = ""; return; }
    meta.textContent = `${j.bdf} · ${j.free_rows} append slots free · IFF starts row ${j.iff_start} · ${j.captured_utc.slice(0, 19)}Z`;
    wrap.innerHTML = j.features.map(f => {
      const [txt, cls] = INV_STATUS[f.status] || [f.status, ""];
      const detail = [f.blocked && `<span class="bad">${esc(f.blocked)}</span>`,
                      f.notes.map(n => `<div class="note">${esc(n)}</div>`).join("")].filter(Boolean).join("<br>");
      return `<div id="invfeat-${esc(f.name)}" class="invfeat" style="padding:6px 0;border-bottom:1px solid var(--border,#333)">` +
        `<b>${esc(f.label)}</b> — <span class="${cls}">${txt}</span><br>
        <span class="note">${esc(f.summary)}</span><br>
        <span class="note">${esc(f.defects)}</span>
        ${detail ? `<details style="margin-top:4px"><summary class="note" style="cursor:pointer">evidence &amp; caveats</summary>${detail}</details>` : ""}
      </div>`;
    }).join("");
  }
  $("invbtn").onclick = loadInventory;
  // ---- self-update: version indicator + one-click GitHub update ----
  // The pill lives in the header (before this script) so parse-time
  // lookup is safe, but every handler re-resolves anyway (the Activity
  // modal lesson: never cache elements across the live-boot boundary).
  let UPD = null, updNow = "", updErr = "";
  // Simple mode: a clear notice above the steps. The button is the one in the
  // top bar, so there is one way to update.
  function updBanner() {
    const el = $("g-update"), j = UPD || {};
    const busy = !!((G.campaign && (G.campaign.running || G.campaign.window_held)) || (G.flash && G.flash.running));
    const show = !!(updNow || updErr || (j.update_available && !j.error && j.status !== "diverged"));
    uiDisp(el, show ? "" : "none");
    if (!show) return;
    const site = /^https:\/\/github\.com\/[\w.\/-]+$/.test(j.url || "") ? j.url.replace(/\.git$/, "") + "/releases/latest" : "";
    uiPaint("g-update", el, updNow
      ? `<b>Updating the console…</b><div class="note">This page reloads by itself when it is done. Do not turn the computer off.</div>`
      : `<div class="bhead"><div><div class="bname">Update available</div><div class="note">${j.remote_version ? `Version ${esc(j.remote_version)}, build ${esc((j.remote || "").slice(0, 7))} is ready.` : "A newer version of the console is ready."} Your scans, backups and settings are kept.</div></div>` +
        `<div class="mbtnrow">` + (site ? `<a class="glink" href="${esc(site)}" target="_blank" rel="noopener">What is new</a>` : ``) +
        `<button class="btn go" id="g-updgo" type="button"${busy ? " disabled" : ""}>Update now</button></div></div>` +
        (busy ? `<div class="note">You can update once the hunt, burn or flash is finished and the window is closed.</div>` : ``) +
        (updErr ? `<div class="bad">The update did not start: ${esc(updErr)}</div>` : ``));
  }
  $("g-update").addEventListener("click", e => { if (e.target.id === "g-updgo" && !e.target.disabled) $("upd-apply").click(); });
  setInterval(() => { if (!document.hidden) updBanner(); }, 2000);
  async function updCheck(force) {
    try {
      const j = await jget("/api/update/check" + (force ? "?force=1" : ""));
      UPD = j;
      renderUpdPill();
    } catch (e) {}
  }
  function renderUpdPill() {
    // 227d F24: mode-aware top-bar pill — the buyer-facing (Simple) face
    // shows at most a neutral version chip; the dev_ahead drift internals
    // move behind title= and the guide's diagnostics line (p70-150-NEW
    // pins the sentence verbatim — MOVED, never deleted). Advanced keeps
    // the full text. Update-button behavior is untouched.
    const j = UPD;
    updBanner();
    if (!j || updNow) return;
    const p = $("upd-pill"), b = $("upd-apply");
    // 7-char short shas on BOTH sides; hashes stay muted, only the
    // word 'available' carries the accent. Tooltip keeps url+branch
    // on every state; errors append the server's error text.
    const tip = (j.url || "?") + " (" + (j.branch || "?") + ")";
    const cur = esc((j.current || "?").slice(0, 7));
    const rem = esc((j.remote || "?").slice(0, 7));
    const simple = document.body.classList.contains("mode-simple");
    const gd = document.getElementById("gdiag-build");
    if (gd) gd.style.display = "none";
    b.style.display = "none";
    p.className = "topbadge";
    // version and build are always visible; what they mean follows
    const have = "Version " + esc(j.version || "?") + " · build " + cur;
    const next = (j.remote_version ? esc(j.remote_version) + ", " : "") + "build " + rem;
    if (j.error) {                    // unreachable || unknown_diff
      p.innerHTML = have + " · update check failed";
      p.title = tip + "\n" + j.error;
    } else if (j.status === "dev_ahead") {
      const dev = "development build · " + j.ahead +
        " changes newer than the last release — the update button is disabled";
      p.innerHTML = have + (simple ? "" : " · newer than the public release");
      p.title = tip + "\n" + dev;     // no apply: it would downgrade
      // the sentence stays VISIBLE somewhere default-facing: the guide's
      // diagnostics line (Simple pane).
      if (gd) { gd.textContent = "diagnostics: " + dev; gd.style.display = ""; }
    } else if (j.status === "diverged") {
      p.innerHTML = have + " · test build, cannot update itself";
      p.title = "The public release is " + next.replace(/&amp;/g, "&") + ". This build has " + j.ahead +
        " changes that are not in it, and lacks " + j.behind +
        " that are. It has to be updated by hand.\n" + tip;
    } else if (j.update_available) {  // real behindness (server-verified)
      p.innerHTML = have + " · <span class=\"updbest\">update available</span>";
      p.title = "New: " + next.replace(/&amp;/g, "&") + "\n" + tip;
      b.style.display = "";
    } else {
      p.innerHTML = have + " · up to date";
      p.title = tip;
    }
  }
  window.__updRender = () => renderUpdPill();   // mode-switch re-render hook
  $("upd-apply").onclick = async () => {
    if (!UPD || !UPD.remote) return;
    if (!confirm("Update the console now?\n\n" +
      "It installs " + (UPD.remote_version ? "version " + UPD.remote_version + ", " : "") + "build " + UPD.remote.slice(0, 7) + ", from\n" + UPD.url + "\n" +
      "and restarts the console. This page then reloads by itself. Your scans, backups and settings are kept.\n\n" +
      "If you changed the console's own files, those changes are lost.")) return;
    const b = $("upd-apply"); b.disabled = true;
    updNow = "1"; updErr = ""; updBanner();
    $("upd-pill").textContent = "updating…";
    try {
      const j = await jpost("/api/update/apply", {});
      if (j.error) {
        updNow = ""; updErr = j.error; updBanner();
        $("upd-pill").textContent = "update refused: " + j.error;
        b.disabled = false;
        return;
      }
      // poll until the NEW version answers, then reload
      const target = j.sha;
      const t = setInterval(async () => {
        try {
          const c = await jget("/api/update/check?force=1");
          if (c.current && c.current.slice(0, 7) === target.slice(0, 7)) {
            clearInterval(t);
            location.reload();
          }
        } catch (e) { /* mid-restart: keep polling */ }
      }, 2000);
    } catch (e) {
      updNow = ""; updErr = "the console did not answer. Reload this page and try again"; updBanner();
      $("upd-pill").textContent = "update request failed: " + e;
      b.disabled = false;
    }
  };
  updCheck(false);
  setInterval(() => { if (!document.hidden) updCheck(false); }, 600000);

  // ---- Activity modal: session history of every console action ----
  // Lines are "date time  request -> answer", both cut short by the server,
  // so facts are picked out by name and anything unknown is left unsaid.
  const ACT_SAY = {
    "/api/burn/check_queue": ["Plan checked", "Plan check refused"],
    "/api/burn/queue_start": ["Burn started", "Burn refused"],
    "/api/glitch/start": ["Hunt started", "Hunt refused"],
    "/api/glitch/stop": ["Stop pressed", "Stop refused"],
    "/api/revert": ["Voltage control handed back to the card", "Voltage control not handed back"],
    "/api/system/reboot": ["Cold restart started", "Cold restart refused"],
    "/api/update/apply": ["Console updated", "Console update refused"],
    "/api/vbios/flash": ["VBIOS flash", "VBIOS flash failed"],
    "/api/vbios/backup": ["VBIOS backup", "VBIOS backup failed"],
    "/api/inforom/flash": ["InfoROM flash", "InfoROM flash failed"],
    "/api/inforom/backup": ["InfoROM backup", "InfoROM backup failed"],
    "/api/inforom/ecc": ["ECC setting", "ECC setting failed"],
    "/api/inforom/ecc_reset": ["ECC reset", "ECC reset failed"],
    "/api/pico/flash": ["Pico firmware flash", "Pico firmware flash failed"],
    "/api/bound_dump": ["Card captured", "Card capture failed"],
    "/api/dumps/dedupe": ["Duplicate captures cleaned up", "Duplicate clean-up failed"],
    "/api/oc": ["Overclock action started", "Overclock action refused"],
    "/api/memory-window": ["Memory window changed", "Memory window not changed"],
    "/api/arm": ["Burn armed", "Arming refused"]};
  const ACT_DRV = {unload: "Driver unloaded", load: "Driver loaded",
    blacklist: "Driver blocked at startup", unblacklist: "Driver allowed at startup"};
  // planning, look-ups and measuring: they change nothing on the card
  const ACT_QUIET = /^\/api\/(ff\/|burn\/preview|adc\/)/;
  function actParse(lines) {
    const out = [];
    for (const raw of lines) {
      const m = /^(\d{4}-\d\d-\d\d) (\d\d:\d\d:\d\d)  (.*)$/.exec(raw);
      if (!m) { if (out.length) out[out.length - 1].raw += "\n" + raw; continue; }
      const cut = m[3].indexOf(" -> "), req = cut < 0 ? m[3] : m[3].slice(0, cut), ans = cut < 0 ? "" : m[3].slice(cut + 4);
      const get = (t, k) => { const r = new RegExp('"' + k + '": ("([^"]*)"|[^,}\\]]+)').exec(t); return r ? (r[2] !== undefined ? r[2] : r[1]) : null; };
      const err = (/(?:^| )ERROR (.*)$/.exec(ans) || /^HTTP [45]\d\d "?(.*?)"?$/.exec(ans) || [])[1];
      const e = {day: m[1], time: m[2], raw, title: "", info: "", tone: err !== undefined ? "bad" : "", quiet: false, n: 1};
      const end = /^END (hunt|burn)$/.exec(req), p = (/^POST (\S+)/.exec(req) || [])[1] || "";
      if (end) {
        const res = get(ans, "result"), shots = get(ans, "shots"), mv = get(ans, "opened_mv");
        const okN = get(ans, "rows_ok"), all = get(ans, "rows_reported");
        const bits = [];
        if (end[1] === "burn") {
          const good = all !== null && okN === all && err === undefined;
          e.title = all === null ? "Burn ended, no rows written" : good ? "Burn ended" : "Burn ended early";
          if (all !== null) bits.push(okN + " of " + all + " reported rows verified");
          e.tone = good ? "ok" : "bad";
        } else {
          e.title = res === "goldilocks" ? "Window opened" : err !== undefined ? "Hunt stopped by a problem"
            : res === "boot-budget" ? "Hunt stopped at the shot limit" : "Hunt ended, no window";
          if (res === "goldilocks") e.tone = "ok";
        }
        if (mv !== null) bits.push("at " + mv + " mV");
        if (shots !== null) bits.push(shots + (shots === "1" ? " shot" : " shots"));
        if (err) bits.push(err);
        e.info = bits.join(", ");
      } else {
        const say = ACT_SAY[p], op = get(req, "op");
        e.quiet = ACT_QUIET.test(p) && !e.tone;
        e.title = p === "/api/driver/op" ? (e.tone ? "Driver change failed" : ACT_DRV[op] || "Driver change")
          : say ? say[e.tone ? 1 : 0]
          : /^update-guard/.test(req) ? "Console update check stopped"
          : e.tone && ACT_QUIET.test(p) ? "A background step failed"
          : p === "/api/ff/plan" ? "Plan worked out" : p === "/api/ff/combined" ? "Burn list made"
          : p === "/api/burn/preview" ? "Row looked up" : p === "/api/adc/stream_start" ? "Voltage measuring started"
          : p === "/api/adc/stream_stop" ? "Voltage measuring stopped"
          : p ? p.replace(/^\/api\//, "").replace(/[\/_-]+/g, " ") : req.slice(0, 80);
        if (err !== undefined) e.info = err;
        else if (/^update-guard/.test(req)) e.info = "nothing was installed";
        else if (p === "/api/burn/check_queue" && get(ans, "count")) { e.info = get(ans, "count") + " rows passed"; e.tone = "ok"; }
        else if (p === "/api/burn/queue_start" && get(ans, "records")) { e.info = get(ans, "records") + " rows, permanent"; e.tone = "warn"; }
        else if (p === "/api/burn/preview" && get(req, "row")) e.info = "row " + get(req, "row");
        else if (p === "/api/update/apply" && get(ans, "sha")) e.info = get(ans, "previous") + " to " + get(ans, "sha");
        else if (p === "/api/system/reboot" && get(req, "off_s")) e.info = "power off for " + get(req, "off_s") + " s";
        else if (p === "/api/dumps/dedupe" && get(ans, "dry_run") === "true") { e.title = "Duplicate captures counted"; e.quiet = true; }
      }
      const last = out[out.length - 1];
      if (last && last.title === e.title && last.info === e.info && last.day === e.day) {
        last.n++; last.time = e.time; last.raw += "\n" + raw;
      } else out.push(e);
    }
    return out.reverse();
  }
  function actDay(d) {
    const t = new Date(d + "T12:00:00"), days = Math.round((new Date().setHours(12, 0, 0, 0) - t) / 864e5);
    const full = t.toLocaleDateString(undefined, {weekday: "long", day: "numeric", month: "long", year: "numeric"});
    return days === 0 ? "Today, " + full : days === 1 ? "Yesterday, " + full : full;
  }
  function actHtml(lines, all) {
    let day = "", h = "";
    for (const e of actParse(all ? lines : lines.filter(l => !/^\S+ \S+  POST \/api\/(ff\/|burn\/preview|adc\/)/.test(l) || / ERROR | HTTP [45]\d\d /.test(l)))) {
      if (e.quiet && !all) continue;
      if (e.day !== day) { day = e.day; h += `<div class="act-day">${esc(actDay(day))}</div>`; }
      h += `<details class="act" data-k="${esc(e.raw.split("\n")[0])}"><summary><span class="act-t">${esc(e.time)}</span>` +
        `<i class="act-dot act-${e.tone || "none"}"></i><span class="act-m"><b>${esc(e.title)}</b>` +
        `${e.n > 1 ? ` <span class="act-n">${e.n} times</span>` : ""}${e.info ? `<span class="act-i">${esc(e.info)}</span>` : ""}</span></summary>` +
        `<pre>${esc(e.raw)}</pre></details>`;
    }
    return h || `<div class="note">${lines.length ? "Only background steps so far. Tick the box above to see them." : "Nothing recorded yet."}</div>`;
  }
  window.__actHtml = actHtml;
  // NB: the modal HTML sits AFTER this script in the document — resolve
  // the elements at CLICK time, never at parse time (null at startup).
  {
    let timer = null, shown = null;
    const draw = async () => {
      const el = $("ab-log"), all = $("ab-all");
      if (!el) return;
      let a;
      try { a = (await jget("/api/actions")).actions || []; }
      catch (e) { if (shown === null) el.textContent = "The history could not be read. Trying again."; return; }
      // touch the page only when there is something new, and then keep the
      // reader's place and whatever they opened
      const key = (all && all.checked) + "|" + a.length + "|" + (a[0] || "") + "|" + (a[a.length - 1] || "");
      if (key === shown) return;
      const open = new Set([...el.querySelectorAll("details[open]")].map(d => d.dataset.k));
      const top = el.scrollTop, before = el.scrollHeight, first = shown === null;
      shown = key;
      el.innerHTML = actHtml(a, all && all.checked);
      el.querySelectorAll("details").forEach(d => { if (open.has(d.dataset.k)) d.open = true; });
      el.scrollTop = first || top < 4 ? 0 : top + el.scrollHeight - before;
    };
    const close = () => {
      const m = $("activity-modal");
      if (m) m.style.display = "none";
      if (timer) { clearInterval(timer); timer = null; }
    };
    $("abtn").onclick = () => {
      const m = $("activity-modal");
      if (!m) return;
      shown = null; $("ab-log").scrollTop = 0;
      $("ab-all").onchange = () => { shown = null; draw(); };
      $("ab-close").onclick = close;
      m.style.display = "flex"; draw(); $("ab-close").focus();
      if (timer) clearInterval(timer);
      timer = setInterval(draw, 4000);
    };
    document.addEventListener("click", ev => {
      const m = $("activity-modal");
      if (m && m.style.display !== "none" && ev.target === m) close();
    });
    document.addEventListener("keydown", ev => { if (ev.key === "Escape" && timer) close(); });
  }
  function halfWrittenText(j) {
    const d = j.doubt || {};
    const lines = [];
    if (d.reason === "unverified") {
      lines.push("The last burn on this card stopped at row " + d.row + " and was never confirmed.");
    } else if (d.reason === "damaged") {
      lines.push("The burn log has a damaged entry, so the last burn may be unfinished.");
    } else {
      lines.push("The burn log can't be read, so the last burn may be unfinished.");
    }
    lines.push("If the row is half-written, turning the power off makes the card start up with it, and it may not start.");
    lines.push("The computer has not been turned off.");
    lines.push("It is safer to press Cancel, scan the card and run Check on the plan again.");
    lines.push("Turn the power off anyway?");
    return lines.join("\n");
  }
  function coldReboot() {
    if (!confirm("Cold reboot: host powers OFF for 60 s (RTC wake), then "
        + "boots.\nThis power-cycles the CARD — a warm reboot does not. "
        + "Continue?")) return;
    const modal = $("reboot-modal"), ph = $("rb-phase"),
          el = $("rb-elapsed"), lg = $("rb-log");
    const rl = m => lg.textContent =
      (lg.textContent ? lg.textContent + "\n" : "") + m;
    const setPhase = (t, c) => { ph.textContent = t; ph.className = "pill " + c; };
    modal.style.display = "flex"; lg.textContent = "";
    const t0 = Date.now();
    const timer = setInterval(
      () => el.textContent = Math.round((Date.now() - t0) / 1000) + " s",
      1000);
    let sawDown = false, done = false;
    function pingLoop() {
      if (done) return;
      const ctl = new AbortController();
      const to = setTimeout(() => ctl.abort(), 2500);
      fetch("/api/driver", {signal: ctl.signal}).then(r => {
        clearTimeout(to);
        if (r.ok && sawDown) {
          done = true; clearInterval(timer);
          setPhase("host is BACK", "okl");
          rl("console reachable — reloading in 3 s");
          setTimeout(() => location.reload(), 3000);
        } else {
          if (!sawDown) rl("still up (power drop pending?)…");
          setTimeout(pingLoop, 2000);
        }
      }).catch(() => {
        clearTimeout(to);
        if (!sawDown) {
          sawDown = true;
          setPhase("OFF — RTC wake ~60 s + boot", "warnl");
          rl("host is down, waiting for it to come back…");
        }
        setTimeout(pingLoop, 2000);
      });
    }
    rl("POST /api/system/reboot …");
    const send = body => jpost("/api/system/reboot", body).then(j => {
      if (j.half_written) {
        if (confirm(halfWrittenText(j))) { rl("continuing at your request"); return send({off_s: 60, ack_half_written: true}); }
        clearInterval(timer); modal.style.display = "none"; return;
      }
      if (j.error) { rl("error: " + j.error); setPhase("failed", "badl");
                     clearInterval(timer); return; }
      if (j.mode === "mock") {   // P4: mock never powers off — say so with
        rl(j.note || "reboot skipped in mock mode — host untouched");
        clearInterval(timer);    // the server's OWN refusal, verbatim, and
        try { if (window.__guideRebootNote) window.__guideRebootNote(j); }
        catch (e) {}             // surface it in the Simple-mode step face
        setTimeout(() => { modal.style.display = "none"; }, 1500);
        return;                  // (previously this looped "still up" forever)
      }
      rl("mode: " + j.mode);
      setPhase("powering off…", "warnl");
      setTimeout(pingLoop, 1500);
    }).catch(() => {   // power dropped before the response arrived — normal
      setPhase("powering off…", "warnl");
      setTimeout(pingLoop, 1500);
    });
    send({off_s: 60});
  }
  renderDrivers();

  // Cold-cycle outcome badge: the console measures the REAL off-time
  // after boot (hardware-agnostic — no BMC needed). Show the verdict of
  // the most recent cycle if it happened in the last 30 min.
  jget("/api/system/reboot/status").then(j => {
    if (!j || !j.at) return;
    if (Date.now() / 1000 - j.at > 1800) return;
    const el = $("coldcycle");
    el.style.display = "";
    el.textContent = j.ok
      ? `✓ cold cycle ok — off ${j.measured_off_s}s` +
        (j.attempts > 1 ? ` (try ${j.attempts})` : "")
      : `✗ cold cycle failed — back on after ${j.measured_off_s}s`;
    el.title = j.note || "";
    el.style.color = j.ok ? "var(--ok,#7d7)" : "var(--bad,#f88)";
  }).catch(() => {});

  // ---------- GPU pane ----------
  $("tab-gpu").innerHTML = `
    <div class="card"><div class="bhead"><div><div class="bname">GPU Info</div><div class="note" id="gt-sum">Loading…</div></div>
      <div class="bacts stgo"><label>Refresh<select id="gmon-sel"><option value="1000" selected>every second</option><option value="2000">every 2 seconds</option><option value="5000">every 5 seconds</option><option value="10000">every 10 seconds</option><option value="0">off</option></select></label>
        <button class="btn" type="button" id="gmon-clear">Clear graphs</button></div></div></div>
    <div class="card" id="gpu-banner" style="margin-top:12px"><h3>Cards</h3>
      <div class="gtwrap"><table class="gtab"><thead><tr><th>Card</th><th title="Streaming multiprocessors and CUDA cores in use">SM / CUDA cores</th><th>Core</th><th>Hotspot</th><th title="Temperature of each memory stack. The hottest has a red border.">Memory stacks<div class="stk">${[..."ABCDEF"].map(x => `<span>${x}</span>`).join("")}</div></th><th>ECC errors</th><th>Power / load</th><th>Memory used</th><th title="Performance state: P0 is full speed, higher numbers save power. An idle card is usually in P8." style="white-space:nowrap">P-state</th><th>Clocks (MHz)</th></tr></thead><tbody id="gt-rows"></tbody></table></div>
    </div>
    <div class="card" style="margin-top:12px"><h3>Live monitor <span class="note mono" id="gmon-card"></span></h3><div id="gmon"></div></div>
    <div class="card" style="margin-top:12px"><h3>Card details</h3><div id="gt-more"></div></div>
    <div class="card" id="t51-gpu-readouts" style="margin-top:12px"><h3>Startup registers</h3>
      <div id="t51-gpu-readouts-body" class="note">Shown only while the NVIDIA driver is unloaded.</div></div>
    <div class="card" style="margin-top:12px"><h3>Full unlock report</h3>
      <div class="actrow"><div class="note">One file with the card's factory state, every burn and its check, and the console's log. Keep it. It helps if the card ever needs a diagnosis. It contains the serial number.</div>
        <div class="mbtnrow"><a class="btn" href="/api/full_report/zip${(typeof reportScopeQs === "function") ? reportScopeQs() : ""}">Download report</a></div></div>
      <details style="margin-top:10px"><summary class="note">Show the report data</summary>
        <pre id="gpu-fr-manifest" class="mono note" style="max-height:340px;overflow:auto">Not loaded yet.</pre></details>
    </div>`;
  // One row per card. Clicking a row only changes what this tab shows; the
  // card used for burns and flashes is chosen at the top of the page.
  let gtView = "", gtList = [], gtInfo = null, gtBusy = false;
  const gtNum = (v, unit) => v === undefined || v === "" || /N\/A|Not Supported/i.test(v) ? "—"
    : (isNaN(+v) ? v : String(Math.round(+v))) + (unit || "");
  // Five steps per sensor: cold, normal, warm, high, hot. The last one starts
  // at the highest normal operating temperature (core 85, memory 95); there is
  // no published limit for the hotspot.
  const BANDS = {core: [40, 60, 75, 85], hotspot: [45, 65, 80, 90], memory: [50, 70, 85, 95]};
  const STEPS = ["cold", "cool", "mild", "warm", "hot"];
  const heat = (v, sensor) => STEPS[BANDS[sensor].filter(x => v >= x).length];
  const tBadge = (v, sensor) => v === null || v === undefined || v === "" || isNaN(+v) ? "—"
    : `<span class="tb ${heat(+v, sensor)}" title="Colour changes at ${BANDS[sensor].join("°, ")}°">${Math.round(+v)}°</span>`;
  // P0 to P2 is working (green), P3 to P7 in between (yellow), P8 and up idle (blue)
  const pBadge = v => { const m = /^P(\d+)$/.exec(v || ""); return !m ? "—"
    : `<span class="tb ${+m[1] < 3 ? "cool" : +m[1] < 8 ? "mild" : "cold"}" title="Green: full speed. Yellow: in between. Blue: idle.">${v}</span>`; };
  // null when the driver gives no ECC readings
  function eccOf(n) {
    const g = k => { const x = parseInt(n[k], 10); return isNaN(x) ? 0 : x; }, mode = n["ecc.mode.current"];
    if (!mode || /N\/A|Not Supported/i.test(mode)) return null;
    return {on: /^enabled/i.test(mode), pend: n["ecc.mode.pending"] !== mode, fixed: g("ecc.errors.corrected.volatile.total"), bad: g("ecc.errors.uncorrected.volatile.total"),
      fixedAll: g("ecc.errors.corrected.aggregate.total"), badAll: g("ecc.errors.uncorrected.aggregate.total"),
      rows: g("remapped_rows.correctable") + g("remapped_rows.uncorrectable"), rowsPend: /^yes/i.test(n["remapped_rows.pending"] || ""), rowsFail: /^yes/i.test(n["remapped_rows.failure"] || "")};
  }
  function eccCell(n) {
    const e = eccOf(n);
    if (!e) return `<span class="note">not reported</span>`;
    if (!e.on) return `<span class="note">ECC off</span>`;
    const all = e.fixedAll + e.badAll;
    return (e.bad || e.rowsFail ? `<span class="tb hot">${e.bad} not corrected</span>` : e.badAll ? `<span class="tb warm">${e.badAll} not corrected</span>` : e.fixed ? `<span class="tb warm">${e.fixed} corrected</span>` : `<span class="tb cool">0</span>`) +
      (all || e.rowsPend ? `<div class="gtsub">` + (all ? `<span class="note">${all} lifetime</span>` : "") + (e.rowsPend ? ` <span class="warn">restart needed</span>` : "") + `</div>` : "");
  }
  // every stack, the hottest one framed; the driver's single value (its
  // hottest stack) stands in when the stacks cannot be read
  const stkCell = (s, one) => {
    const t = (s || []).map(x => x.temp).filter(x => x !== null), top = Math.max(...t);
    if (!t.length) return tBadge(one, "memory");
    return `<div class="stk">${s.map(x => { const on = x.state === "active", hot = on && x.temp === top;
      return `<span${hot ? ` class="top"` : ``} title="Stack ${esc(x.stack)}${!on ? ": not in use on this card" : hot ? ": hottest" : ""}">` +
        (on ? tBadge(x.temp, "memory") : `<span class="note">off</span>`) + `</span>`; }).join("")}</div>`;
  };
  const gtShown = () => gtList.some(g => g.bdf === gtView) ? gtView
    : (gtList.find(g => g.bdf === selBdf()) || gtList[0] || {}).bdf || "";
  function gtCells(g) {
    const n = g.stats;
    const card = `<button class="gtbtn" type="button" data-bdf="${esc(g.bdf)}"><b class="mono">${esc(g.bdf)}</b>` +
      `<span class="gtsub" style="display:block">${esc((g.name || (g.ga100 ? "GA100 card" : "GPU")).replace(/^NVIDIA /, ""))}</span></button>`;
    if (!n) return [card, "", `<span class="note gtnone">${g.driver ? "no reading" : "driver not loaded"}</span>`, "", "", "", "", "", "", ""];
    return [card, g.sm ? `${g.sm} SM<div class="gtsub note">${g.sm * 64} CUDA</div>` : "—", tBadge(n["temperature.gpu"], "core"), tBadge(n["temperature.hotspot"], "hotspot"), stkCell(g.stacks, n["temperature.memory"]), eccCell(n),
      `<span class="c-pow">${gtNum(n["power.draw"], " W")}</span><div class="c-load">${gtNum(n["utilization.gpu"], "%")}</div>`,
      `<span class="c-mem">` + (+n["memory.used"] / 1024).toFixed(1) + ` GB</span><div class="gtsub note">of ${gtNum(+n["memory.total"] / 1024, " GB")}</div>`, pBadge(n.pstate),
      `core ${gtNum(n["clocks.sm"])}<div>mem ${gtNum(n["clocks.mem"])}</div>`];
  }
  function gtPaint() {
    const body = $("gt-rows"); if (!body) return;
    const ids = gtList.map(g => g.bdf).join();
    if (body.dataset.ids !== ids) {          // cards came or went: new rows
      body.dataset.ids = ids;
      body.innerHTML = gtList.map(() => `<tr>${"<td></td>".repeat(10)}</tr>`).join("");
    }
    gtList.forEach((g, i) => {               // otherwise only changed cells
      const tr = body.rows[i]; tr.className = g.bdf === gtShown() ? "on" : "";
      gtCells(g).forEach((h, k) => { const td = tr.cells[k]; if (td.__h !== h) { td.innerHTML = h; td.__h = h; } });
      tr.cells[0].firstChild.setAttribute("aria-pressed", String(g.bdf === gtShown()));
    });
    const st = gtList.map(g => g.stats).filter(Boolean), sum = k => st.reduce((a, n) => a + (+n[k] || 0), 0);
    uiText($("gt-sum"), !gtList.length ? "No NVIDIA GPU found." : gtList.length + (gtList.length === 1 ? " GPU" : " GPUs") +
      (st.length ? ` · ${Math.round(sum("power.draw"))} W in total · hottest ${Math.max(...st.map(n => +n["temperature.gpu"] || 0))} °C` : "") +
      (st.some(eccOf) ? ` · ${st.map(eccOf).filter(Boolean).reduce((a, e) => a + e.fixed + e.bad, 0)} ECC errors since the driver loaded` : ""));
    const g = gtList.find(x => x.bdf === gtShown()), n = (g || {}).stats || {};
    const more = [["Driver", n["driver_version"] || (g && g.driver) || "not loaded"], ["Memory load", n["utilization.memory"] && gtNum(n["utilization.memory"], "%")],
      ["Fan", n["fan.speed"] && gtNum(n["fan.speed"], "%").replace("—", "")], ["Power state", n["pstate"]],
      ["Power limit", n["power.limit"] && gtNum(n["power.limit"], " W")], ["PCIe", n["pcie.link.gen.current"] && `Gen${gtNum(n["pcie.link.gen.current"])} x${gtNum(n["pcie.link.width.current"])}, up to Gen${gtNum(n["pcie.link.gen.max"])}`]].filter(x => x[1]);
    const link = gtInfo && gtInfo.bdf === gtShown() ? (gtInfo.link || []) : [];
    uiPaint("gt-more", $("gt-more"), !g ? "" : `<div class="bcond" style="grid-template-columns:repeat(auto-fit,minmax(130px,1fr))">${more.map(([k, v]) => `<div><b>${esc(v)}</b><span>${k}</span></div>`).join("")}</div>` +
      (link.length ? `<details class="note" style="margin-top:12px"><summary>PCIe link details</summary>${link.map(l => `<div class="mono">${esc(l)}</div>`).join("")}</details>` : ""));
    uiText($("gmon-card"), gtShown());
  }
  $("gt-rows").addEventListener("click", ev => {
    const tr = ev.target.closest("tr"); if (!tr) return;
    const g = gtList[tr.rowIndex - 1]; if (!g || g.bdf === gtShown()) return;
    gtView = g.bdf; gmonHist.length = 0; gtPaint(); gmonTick();
  });
  async function renderGpu(pre) {
    // every card in one request; `pre` (from gmonTick) carries the shown
    // card's PCIe link lines
    let list = null;
    if (!pre) {
      try { list = await jget("/api/gpus/all"); } catch (e) { return; }
      // task 52: raw full-report manifest view — read-only GET, one fetch
      // per tab (re)paint, never on the 1 s monitor tick
      const el = document.getElementById("gpu-fr-manifest");
      if (el) {
        el.textContent = "fetching /api/full_report…";
        // G12: the manifest view is scoped to THIS selection too — same
        // query as the download beside it (bdf + live chip witness).
        const frQs = (typeof reportScopeQs === "function")
          ? reportScopeQs() : "";
        jget("/api/full_report" + frQs).then(j => {
          el.textContent = JSON.stringify(j, null, 1).slice(0, 24000);
        }).catch(e => { el.textContent = "manifest fetch failed: " + e; });
      }
    }
    if (pre) gtInfo = pre;
    if (!list) {
      if (gtBusy) { gtPaint(); return; }
      gtBusy = true;
      try { list = await jget("/api/gpus/all"); } catch (e) {} finally { gtBusy = false; }
    }
    if (list && list.gpus) gtList = list.gpus;
    gtPaint();
  }
  // ---- nvtop-style live monitor ----
  const gmonHist = [];
  const gmonMs = () => +(localStorage.getItem("ga100.gmonMs") || "1000");
  const gnum = v => { const x = parseFloat(v); return isNaN(x) ? null : x; };
  // The table above has the current numbers; this shows how they move.
  const HEAT = {cold: "#58a6ff", cool: "#22c55e", mild: "#eab308", warm: "#fb8c3c", hot: "#f85149"};
  const GM = [["Load", "util", "%", () => [0, 100], null, "#22d3ee"],
    ["Memory used", "vram", " GB", l => [0, l.vrammax], v => (v / 1024).toFixed(1), "#e879f9"],
    ["Power", "pw", " W", l => [0, l.pwmax], null, "#eab308"],
    ["Core temperature", "temp", " °C", () => [20, 100], null, v => HEAT[heat(v, "core")]],
    ["Hotspot temperature", "htemp", " °C", () => [20, 100], null, v => HEAT[heat(v, "hotspot")]],
    ["Memory temperature", "mtemp", " °C", () => [20, 100], null, v => HEAT[heat(v, "memory")]]];
  function gmonEcc(e) {
    const row = (k, a, b) => `<div class="gmecc"><span class="note">${k}</span><span class="${a ? "warn" : "ok"}">${a} corrected</span><span class="${b ? "bad" : "ok"}">${b} not corrected</span></div>`;
    return `<div class="gmcell dbl"><div class="gmhead"><span class="note">ECC memory protection</span><b class="${e && e.on ? "ok" : "warn"}">${!e ? "—" : e.on ? "on" : "off"}</b></div>` +
      (!e ? `<div class="note">This card does not report ECC.</div>` : (e.pend ? `<div class="warn">Changes after the next restart.</div>` : "") + (!e.on ? "" :
        row("Since driver load", e.fixed, e.bad) + row("Lifetime", e.fixedAll, e.badAll) +
        `<div class="note">${e.rows ? `${e.rows} bad memory row${e.rows === 1 ? "" : "s"} replaced with spares` : "No bad memory rows"}</div>` +
        (e.rowsPend ? `<div class="warn">Restart to finish replacing a bad row.</div>` : "") + (e.rowsFail ? `<div class="bad">A bad memory row could not be replaced.</div>` : ""))) + `</div>`;
  }
  function gmonRender() {
    const el = $("gmon"), last = gmonHist[0];
    if (!last || last.err) {
      uiPaint("gmon", el, last ? `<div class="gmon-err">${esc(last.err)}</div>` : `<div class="note">Waiting for the first reading.</div>`);
      return;
    }
    if (!$("gm-graphs")) uiPaint("gmon", el, `<div class="gmgrid" id="gm-graphs"></div><div class="note" id="gm-span"></div><div id="gm-procs"></div>`);
    const seen = gmonHist.filter(s => !s.err).reverse(), W = 240, H = 44;
    uiPaint("gm-graphs", $("gm-graphs"), GM.map(([name, key, unit, range, show, tint]) => {
      const f = show || (v => String(Math.round(v))), [lo, hi] = range(last);
      const pts = seen.map((s, i) => [i, s[key]]).filter(p => p[1] !== null && p[1] !== undefined), v = pts.map(p => p[1]);
      const xy = pts.map(([i, y]) => (seen.length > 1 ? i / (seen.length - 1) * W : W).toFixed(1) + "," +
        (H - 1 - Math.max(0, Math.min(1, (y - lo) / ((hi - lo) || 1))) * (H - 2)).toFixed(1)).join(" ");
      const col = !v.length ? "inherit" : typeof tint === "function" ? tint(v[v.length - 1]) : tint;
      return `<div class="gmcell" style="--gm:${col}"><div class="gmhead"><span class="note">${name}</span><b style="color:${col}">${v.length ? f(v[v.length - 1]) + unit : "—"}</b></div>` +
        `<svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" role="img" aria-label="${name} over time"><polyline points="${xy}"/></svg>` +
        `<div class="note">${v.length ? "low " + f(Math.min(...v)) + " · high " + f(Math.max(...v)) : "no reading"}</div></div>`;
    }).join("") + gmonEcc(last.ecc));
    const sec = Math.round((gmonHist.length - 1) * (gmonMs() || 1000) / 1000);
    uiText($("gm-span"), sec < 60 ? `Last ${sec} seconds` : `Last ${Math.round(sec / 60)} minutes`);
    const apps = last.apps || [];
    uiPaint("gm-procs", $("gm-procs"), apps.length ? `<div class="gtwrap" style="margin-top:10px"><table class="gtab still"><thead><tr><th>Program</th><th>User</th><th>GPU memory</th><th>PID</th></tr></thead><tbody>` +
      apps.map(a => `<tr><td class="mono">${esc(a.cmd)}</td><td>${esc(a.user)}</td><td>${esc(a.mem)} MiB</td><td>${esc(a.pid)}</td></tr>`).join("") + `</tbody></table></div>`
      : `<div class="note">No program is using this GPU.</div>`);
  }
  async function gmonTick() {
    try {
      const want = gtShown();
      const j = await jget("/api/gpu" + (want ? "?bdf=" + encodeURIComponent(want) : bdfQs()));
      if (want && want !== gtShown()) return;      // another row was clicked
      renderGpu(j);
      const n = j.nvidia || {};
      const t = new Date().toTimeString().slice(0, 8);
      if (n.error) { gmonHist.unshift({t, err: n.error}); }
      else {
        const lim = gnum(n["power.limit"]) || 300;
        const tot = gnum(n["memory.total"]) || 81920;
        gmonHist.unshift({t, name: (n["name"] || "GPU") + (j.bdf ? " · " + j.bdf : ""),
          mtemp: gnum(n["temperature.memory"]), htemp: gnum(n["temperature.hotspot"]), ecc: eccOf(n),
          temp: gnum(n["temperature.gpu"]), util: gnum(n["utilization.gpu"]),
          memu: gnum(n["utilization.memory"]), pw: gnum(n["power.draw"]),
          pwmax: lim, sm: gnum(n["clocks.sm"]), mc: gnum(n["clocks.mem"]),
          fan: gnum(n["fan.speed"]), vram: gnum(n["memory.used"]), vrammax: tot,
          gen: n["pcie.link.gen.current"], lanes: n["pcie.link.width.current"],
          apps: j.apps || []});
      }
      if (gmonHist.length > 120) gmonHist.pop();
      gmonRender();
    } catch (e) {}
  }
  let gmonTimer = null;
  function gmonStart() {
    if (gmonTimer) { clearInterval(gmonTimer); gmonTimer = null; }
    const ms = gmonMs();
    if (ms > 0) { gmonTick(); gmonTimer = setInterval(
      () => { if (!document.hidden) gmonTick(); }, ms); }
  }
  $("gmon-sel").value = String(gmonMs());
  $("gmon-sel").onchange = e => {
    localStorage.setItem("ga100.gmonMs", e.target.value); gmonStart();
  };
  $("gmon-clear").onclick = () => { gmonHist.length = 0; gmonRender(); };
  renderGpu();

  // ---------- Overclock pane ----------
  $("tab-oc").innerHTML = `
    <div class="card" id="oc-note" style="display:none"></div>
    <div id="oc-main" style="display:none">
      <div class="card" id="oc-head"></div>
      <div class="tiles" id="oc-now"></div>
      <div class="cols two"><div class="card" id="oc-over"></div><div class="card" id="oc-lock"></div></div>
      <div class="cols three">
        <div class="card"><h3>Core and power</h3>
          <div class="ocf"><label>Core offset, MHz<input type="number" id="oc-offset" min="0" value="0"></label>
            <label>Highest core clock, MHz<input type="number" id="oc-clock" min="0" value="0"></label>
            <label>Power limit, W<input type="number" id="oc-power" value="0"></label></div>
          <div class="note" id="oc-corenote"></div>
          <div class="mbtnrow"><button class="btn go" type="button" data-oc="core">Apply</button><button class="btn" type="button" data-oc="core_reset">Back to normal</button></div></div>
        <div class="card"><h3>Memory clock</h3>
          <div class="ocf"><label>Target, MHz<select id="oc-mult"></select></label><label>Memory tests<input type="number" id="oc-sweeps" min="1" max="20" value="4"></label></div>
          <div class="note" id="oc-memnote"></div>
          <div class="mbtnrow"><button class="btn go" type="button" data-oc="memory">Test and apply</button><button class="btn" type="button" data-oc="memory_reset">Back to normal</button></div></div>
        <div class="card"><h3>Presets and startup</h3><div id="oc-presets" class="mbtnrow" style="margin:0 0 8px"></div>
          <div class="mbtnrow" style="margin:0"><button class="btn" type="button" data-oc="preset_save">Save these values as a preset</button></div>
          <div class="note" id="oc-startnote" style="margin-top:12px"></div>
          <div class="mbtnrow"><button class="btn" type="button" data-oc="startup_on">Apply at every startup</button><button class="btn" type="button" data-oc="startup_off">Do not apply at startup</button></div></div>
      </div>
      <label class="note" id="oc-allrow" style="display:none;margin-top:12px"><input type="checkbox" id="oc-all"> Use these buttons for every card in the list</label>
      <div class="card" id="oc-job" style="display:none;margin-top:12px" aria-live="polite"></div>
      <div class="card" id="oc-cards" style="margin-top:12px"><h3>Cards</h3><div class="gtwrap"><table class="gtab"><thead><tr><th>Card</th><th>Core offset</th><th>Core</th><th title="Performance state: P0 is full speed, higher numbers save power. An idle card is usually in P8.">P-state</th><th>Power</th><th>Temp</th><th>Memory clock</th><th>Overrides</th><th>Startup</th></tr></thead><tbody id="oc-rows"></tbody></table></div></div>
      <div class="card" style="margin-top:12px"><h3>Recent actions</h3><div class="gtwrap" tabindex="0" role="region" aria-label="Recent actions"><table class="gtab still"><thead><tr><th>Time</th><th>Action</th><th>Result</th><th>Details</th></tr></thead><tbody id="oc-log"></tbody></table></div></div>
    </div>`;
  const OC = {st: null, bdf: "", filled: "", busy: false};
  const OCSAY = {overrides_install: "Install ROM overrides", overrides_remove: "Remove ROM overrides", core: "Core and power", core_reset: "Core and power back to normal",
    memory: "Memory clock", memory_reset: "Memory clock back to normal", memlock_install: "Install memory clock unlock", memlock_remove: "Remove memory clock unlock", benchmark: "Benchmark", stress: "Stress test", startup_on: "Apply at startup", startup_off: "Do not apply at startup"};
  const ocCards = () => ((OC.st || {}).cards || []).filter(c => !c.error);
  const ocCard = () => ocCards().find(c => c.bdf === OC.bdf) || ocCards()[0];
  const ocStart = s => !s ? "off" : `+${s.offset} MHz, ${s.power} W` + (s.mult ? `, memory ${s.mult * OC.st.mhz} MHz` : "");
  // ---------- Benchmark tab: same cards, job and poll as Overclock ----------
  const BENCH = [["Compute", "gflops", [["fp32", "32-bit float"], ["fp16", "16-bit float"], ["fp64", "64-bit float"], ["int32", "32-bit integer"]]],
    ["Card memory", "gbs", [["read", "Read"], ["write", "Write"], ["copy", "Copy, read and write"]]],
    ["System and PCIe", "gbs", [["to_card", "System to card"], ["to_system", "Card to system"], ["both", "Both ways at once"], ["system", "System memory copy"]]]];
  const bNum = (k, v) => ["fp32", "fp16", "fp64", "int32"].includes(k) ? [(v / 1000).toFixed(2), k === "int32" ? "TIOPS" : "TFLOPS"] : [v >= 100 ? Math.round(v).toLocaleString("en-US") : v.toFixed(1), "GB/s"];
  const bOff = r => r.offset === null || r.offset === undefined ? "—" : (r.offset > 0 ? "+" : "") + r.offset + " MHz";
  const bWhen = t => String(t).replace("T", " ").slice(0, 16);
  // under 1% is the normal difference between two equal runs
  const bDiff = (v, was) => { if (!was || !v) return ""; const d = (v / was - 1) * 100; return Math.abs(d) < 1 ? "no change" : `<span class="${d > 0 ? "bup" : "bdown"}">${d > 0 ? "+" : "−"}${Math.abs(d).toFixed(1)}%</span>`; };
  function benchPaint() {
    const s = OC.st; if (!s) return; const c = ocCard(), job = s.job || {}, box = $("tab-bench"), n = ocCards().length;
    if (!c) { uiPaint("bench", box, `<div class="card"><div class="bempty"><b>No card to measure</b>${esc(s.note || "Load the NVIDIA driver first.")}</div></div>`); return; }
    const runs = ((s.bench || {})[c.serial] || []).slice().reverse(), r = runs[0], old = runs.slice(1), o = old.find(x => x.t === OC.cmp) || old[0];
    const mine = job.op === "benchmark", run = mine && job.running, lock = job.running || OC.busy, st = job.step, pct = st ? Math.round(st[0] / st[1] * 100) : 0;
    let h = `<div class="card"><div class="bhead"><div><div class="bname">${esc((c.name || "GPU").replace(/^NVIDIA /, ""))}</div><div class="note"><span class="mono">${esc(c.bdf)}</span>${r ? `, last measured ${esc(bWhen(r.t))}` : ""}</div></div>` +
      `<div class="bacts">${n > 1 ? `<select id="bench-card" aria-label="Card to measure">${ocCards().map(x => `<option value="${esc(x.bdf)}"${x === c ? " selected" : ""}>${esc(x.bdf)} ${esc((x.name || "").replace(/^NVIDIA /, ""))}</option>`).join("")}</select>` : ""}` +
      `<button class="btn bgo" type="button" id="bench-run"${lock ? " disabled" : ""}>${run ? "Measuring…" : r ? "Run again" : "Run benchmark"}</button></div></div>` +
      (run ? `<div class="bprog" role="status"><div><span>${st ? "Testing " + esc(st[2]) : "Preparing the card"}</span><span>${st ? `${st[0] + 1} of ${st[1]}` : ""}</span></div><span class="btrack"><b style="width:${pct}%"></b></span></div>` : "") +
      (mine && job.error ? `<div class="bwarn">${esc(job.error)}</div>` : r && r.wrong ? `<div class="bwarn">The card made ${esc(r.wrong)} calculation errors. Lower the core offset or the memory clock.</div>` : "") + `</div>`;
    if (!r) h += run ? "" : `<div class="card" style="margin-top:12px"><div class="bempty"><b>No results yet</b>Measures compute speed, card memory and the PCIe link in about 10 seconds. Close programs that use the card first.</div></div>`;
    else {
      const bar = (g, k) => { const top = (r.max || {})[k], at = v => Math.min(100, v / top * 100).toFixed(1), was = o && o[g][k]; if (!top) return "";
        return `<span class="btrack"><b style="width:${at(r[g][k])}%"></b>${was && was <= top ? `<i style="left:${at(was)}%" title="Earlier run"></i>` : ""}</span>`; };
      const share = k => { const top = (r.max || {})[k], v = r.gflops[k] || r.gbs[k]; return top ? Math.min(100, Math.round(v / top * 100)) + "% of limit" : "limit not known"; };
      h += `<div class="bgrid">` + BENCH.map(([title, g, list]) => { const [f, ...rest] = list.filter(([k]) => r[g][k] !== undefined); if (!f) return ""; const [v, u] = bNum(f[0], r[g][f[0]]);
        return `<div class="card" data-group="${g}"><h3>${title}</h3><div class="bbig" data-bench="${f[0]}">${v} <small>${u}</small></div><div class="bcap"><span>${f[1]}</span><span>${[share(f[0]), bDiff(r[g][f[0]], o && o[g][f[0]])].filter(Boolean).join(", ")}</span></div>${bar(g, f[0])}` +
          rest.map(([k, name]) => { const [w, x] = bNum(k, r[g][k]); return `<div class="brow" data-bench="${k}"><div><span>${name}</span><b class="v">${w} ${x}</b></div>${bar(g, k)}</div>`; }).join("") + `</div>`; }).join("") + `</div>` +
        `<div class="note" style="margin:10px 2px 0">A full bar is the most this card can do at the clocks and PCIe link of this run.${o ? " The white mark is the run it is compared with." : ""}</div>`;
      const mhz = (r.clock || {}).fp32, facts = [["Core clock", mhz ? mhz + " MHz" : "—"], ["Core offset", bOff(r)], ["Memory clock", r.mem ? r.mem + " MHz" : "—"], ["Compute units", r.sms || "—"], ["PCIe link", r.pcie && r.pcie[0] ? `Gen ${r.pcie[0]} x${r.pcie[1]}` : "—"],
        ["Highest power", r.power ? r.power + " W" : "—"], ["Highest temperature", r.temp ? r.temp + " °C" : "—"], ["Calculation errors", r.wrong ? r.wrong : "None"]];
      h += `<div class="card" style="margin-top:12px"><h3>Test conditions</h3><div class="bcond">${facts.map(([a, b]) => `<div><b${a === "Calculation errors" ? ` class="${r.wrong ? "bad" : "ok"}"` : ""}>${esc(b)}</b><span>${a}</span></div>`).join("")}</div></div>`;
      const cell = (x, g, k) => x[g][k] === undefined ? "—" : bNum(k, x[g][k]).join(" ");
      h += `<div class="card" style="margin-top:12px"><h3>History</h3><div class="gtwrap"><table class="gtab btab"><thead><tr><th>Run</th><th class="n">Core offset</th><th class="n">Memory clock</th><th class="n">32-bit float</th><th class="n">Memory read</th><th class="n">System to card</th><th></th></tr></thead><tbody>` +
        runs.map((x, i) => `<tr class="${x === o ? "on" : ""}" data-run="${esc(x.t)}"><td>${esc(bWhen(x.t))}</td><td class="n">${bOff(x)}</td><td class="n">${x.mem ? x.mem + " MHz" : "—"}</td><td class="n">${cell(x, "gflops", "fp32")}</td><td class="n">${cell(x, "gbs", "read")}</td><td class="n">${cell(x, "gbs", "to_card")}</td>` +
          `<td>${i === 0 ? "Shown above" : x === o ? "Compared" : `<button class="gtbtn" type="button" style="color:var(--accent)">Compare</button>`}</td></tr>`).join("") + `</tbody></table></div></div>`;
    }
    uiPaint("bench", box, h);
  }
  // ---------- Stress test tab: same cards, job and poll as Overclock ----------
  const STK = {memory: ["Memory test", "Fills all free memory, reads it back twice and checks every value. Use it after a memory clock change."],
    load: ["Full load test", "Loads the compute units and the memory together and checks every result. Use it to test the core offset, power and cooling."]};
  const stTime = m => m < 60 ? m + (m === 1 ? " minute" : " minutes") : m / 60 + (m === 60 ? " hour" : " hours");
  const stClock = t => [t / 3600, t / 60 % 60, t % 60].map(x => String(Math.floor(x)).padStart(2, "0")).slice(t >= 3600 ? 0 : 1).join(":");
  const stBig = (k, v) => k === "memory" ? (v >= 1000 ? [(v / 1000).toFixed(1), "TB"] : [Math.round(v), "GB"]) : [Math.round(v).toLocaleString("en-US"), "trillion"];
  const stHex = v => "0x" + (v >>> 0).toString(16).toUpperCase().padStart(8, "0");
  function stressPaint() {
    const s = OC.st; if (!s) return; const c = ocCard(), job = s.job || {}, box = $("tab-stress"), n = ocCards().length;
    if (!c) { uiPaint("stress", box, `<div class="card"><div class="bempty"><b>No card to test</b>${esc(s.note || "Load the NVIDIA driver first.")}</div></div>`); return; }
    const mine = job.op === "stress", run = mine && job.running, lock = job.running || OC.busy, v = run ? job.live : null;
    const kind = (v && v.kind) || OC.kind || "memory", mins = s.stress_minutes || [5], min = mins.includes(OC.minutes) ? OC.minutes : mins.includes(5) ? 5 : mins[0];
    const runs = ((s.stress || {})[c.serial] || []).slice().reverse(), r = runs[0], deg = x => x ? x + " °C" : "—";
    const cell = (a, b, cls) => `<div><b${cls ? ` class="${cls}"` : ""}>${b}</b><span>${a}</span></div>`;
    const ecc = e => !e || e[0] === null || e[0] === undefined ? "Off" : e[0] + (e[1] || 0) ? `${e[0]} fixed, ${e[1] || 0} lost` : "None", ebad = e => e && (e[0] || e[1]);
    let h = `<div class="card"><div class="bhead"><div><div class="bname">${esc((c.name || "GPU").replace(/^NVIDIA /, ""))}</div><div class="note"><span class="mono">${esc(c.bdf)}</span>${r ? `, last tested ${esc(bWhen(r.t))}` : ""}</div></div><div class="bacts stgo">` +
      (n > 1 ? `<select id="stress-card" aria-label="Card to test"${lock ? " disabled" : ""}>${ocCards().map(x => `<option value="${esc(x.bdf)}"${x === c ? " selected" : ""}>${esc(x.bdf)} ${esc((x.name || "").replace(/^NVIDIA /, ""))}</option>`).join("")}</select>` : "") +
      (run ? `<button class="btn danger" type="button" id="stress-stop"${OC.stopping ? " disabled" : ""}>${OC.stopping ? "Stopping…" : "Stop test"}</button>`
        : `<label>Time<select id="stress-min"${lock ? " disabled" : ""}>${mins.map(m => `<option value="${m}"${m === min ? " selected" : ""}>${stTime(m)}</option>`).join("")}</select></label><button class="btn bgo" type="button" id="stress-run"${lock ? " disabled" : ""}>Start test</button>`) + `</div></div>` +
      (run ? `<div class="bprog" role="status"><div><span>${v ? STK[kind][0] + " running" : "Preparing the card"}</span><span>${v ? `${stClock(Math.min(v.t, v.of))} of ${stClock(v.of)}` : ""}</span></div><span class="btrack"><b style="width:${v ? Math.min(100, v.t / v.of * 100).toFixed(1) : 0}%"></b></span></div>` : "") +
      (mine && !run && job.error && !(r && r.text && job.error.includes(r.text)) ? `<div class="bwarn">${esc(job.error)}</div>` : "") + `</div>` +
      `<div class="card" style="margin-top:12px"><h3>Test</h3><div class="stpick">${Object.entries(STK).map(([k, [t, d]]) => `<button type="button" data-kind="${k}" aria-pressed="${k === kind}"${lock ? " disabled" : ""}><b>${t}</b><span>${d}</span></button>`).join("")}</div>` +
      `<div class="note" style="margin-top:12px">Close programs that use the card first. The test stops by itself if the card gets too hot.</div></div>`;
    if (v) { const [a, u] = stBig(kind, v.moved);
      h += `<div class="bgrid"><div class="card"><h3>Errors</h3><div class="bbig ${v.errors ? "bad" : "ok"}" id="stress-errors">${v.errors.toLocaleString("en-US")}</div><div class="bcap"><span>wrong values so far</span></div></div>` +
        `<div class="card"><h3>${kind === "memory" ? "Written and read" : "Calculations checked"}</h3><div class="bbig">${a} <small>${u}</small></div><div class="bcap"><span>${kind === "memory" ? `${v.gb} GB tested, ${v.passes} passes, ${Math.round(v.speed).toLocaleString("en-US")} GB/s` : `${v.speed} TFLOPS`}</span></div></div>` +
        `<div class="card"><h3>Power</h3><div class="bbig">${v.power || "—"} <small>W</small></div><div class="bcap"><span>core clock ${v.clock || "—"} MHz</span></div></div></div>` +
        `<div class="card" style="margin-top:12px"><div class="bcond">${cell("Core temperature", deg(v.temp))}${cell("Memory temperature", deg(v.mtemp))}${cell("Memory errors seen by ECC", ecc(v.ecc), ebad(v.ecc) ? "bad" : "")}${cell("Memory clock", c.mem ? c.mem.mhz + " MHz" : "—")}</div></div>`;
    } else if (!run && r) { const t = r.top || {}, held = r.held || {};
      h += `<div class="card" style="margin-top:12px"><h3>Last result</h3><div class="bbig ${r.good ? "ok" : r.good === false ? "bad" : "warn"}" id="stress-result">${r.good ? "Passed" : r.good === false ? "Failed" : "Stopped early"}</div><div class="bcap"><span>${esc(STK[r.kind][0])}, ${esc(bWhen(r.t))}: ${esc(r.text)}</span></div>` +
        (r.good === false && !r.hot ? `<div class="bwarn">${r.kind === "memory" ? "Lower the memory clock and test again." : "Lower the core offset or the memory clock and test again."} If it also fails at normal clocks, the card may be faulty.</div>` : r.hot ? `<div class="bwarn">Improve the cooling or lower the power limit, then test again.</div>` : "") +
        (r.failed ? "" : `<div class="bcond" style="margin-top:14px">${[["Time", stClock(r.seconds)], [r.kind === "memory" ? "Memory tested" : "Speed", r.kind === "memory" ? r.gb + " GB" : r.speed + " TFLOPS"], [r.kind === "memory" ? "Written and read" : "Calculations checked", stBig(r.kind, r.moved).join(" ")], ["Memory errors seen by ECC", ecc(r.ecc)],
          ["Highest core temperature", deg(t.temp)], ["Highest memory temperature", deg(t.mtemp)], ["Highest power", t.power ? t.power + " W" : "—"], ["Clock lowered by", [held.power > 5 && `power, ${held.power}% of the time`, held.heat > 5 && `heat, ${held.heat}% of the time`].filter(Boolean).join("; ") || "nothing"]].map(([a, b]) => cell(a, esc(b))).join("")}</div>`) +
        ((r.examples || []).length ? `<details class="note" style="margin-top:14px"><summary>Error details</summary><div>${r.kind === "memory" ? `${r.again} still wrong when read again. ${r.faded} in data that was written once and kept. ` : ""}${r.one_bit} with a single wrong bit.</div><div class="gtwrap"><table class="gtab btab"><thead><tr><th>Place</th><th>Expected</th><th>Found</th><th>When</th></tr></thead><tbody>${r.examples.map(e => `<tr class="mono"><td>${r.kind === "memory" ? (e.at / 1e9).toFixed(3) + " GB" : "result " + e.at / 4}</td><td>${stHex(e.want)}</td><td>${stHex(e.got)}</td><td>${esc(e.when)}</td></tr>`).join("")}</tbody></table></div></details>` : "") + `</div>`;
    } else if (!run) h += `<div class="card" style="margin-top:12px"><div class="bempty"><b>No results yet</b>Start with 5 minutes. Use 2 hours before you rely on an overclock.</div></div>`;
    if (runs.length) h += `<div class="card" style="margin-top:12px"><h3>History</h3><div class="gtwrap"><table class="gtab btab"><thead><tr><th>Run</th><th>Test</th><th>Result</th><th class="n">Time</th><th class="n">Core offset</th><th class="n">Memory clock</th><th class="n">Power limit</th><th class="n">Highest temp</th></tr></thead><tbody>` +
      runs.map(x => `<tr><td>${esc(bWhen(x.t))}</td><td>${STK[x.kind][0]}</td><td><span class="slv ${x.good ? "g" : x.good === false ? "e" : "w"}">${x.good ? "Passed" : x.good === false ? "Failed" : "Stopped"}</span></td><td class="n">${x.seconds === undefined ? "—" : stClock(x.seconds)}</td><td class="n">${bOff(x)}</td><td class="n">${x.mem ? x.mem + " MHz" : "—"}</td><td class="n">${x.power_limit ? x.power_limit + " W" : "—"}</td><td class="n">${deg((x.top || {}).temp)}</td></tr>`).join("") + `</tbody></table></div></div>`;
    uiPaint("stress", box, h);
  }
  function ocPaint() {
    const s = OC.st; if (!s) return; if (!(s.job || {}).running) OC.stopping = false; benchPaint(); stressPaint();
    const c = ocCard(), job = s.job || {};
    const errs = (s.cards || []).filter(x => x.error).map(x => `<div class="warn">${esc(x.bdf)}: ${esc(x.error)}</div>`).join("");
    uiPaint("oc-note", $("oc-note"), (s.note ? `<div>${esc(s.note)}</div>` : "") + errs); uiDisp($("oc-note"), s.note || errs ? "" : "none");
    uiDisp($("oc-main"), c ? "" : "none"); if (!c) return;
    const lock = job.running || OC.busy, o = c.offset, m = c.mem, max = Math.min(s.max_offset, o ? o.max : 0);
    // overrides cover every supported card at once
    const fit = ocCards().filter(x => x.supported), on = fit.filter(x => x.overrides === "on").length, wait = fit.filter(x => x.overrides === "waiting").length;
    const btn = (op, t, cls) => `<button class="btn ${cls || ""}" type="button" data-oc="${op}"${lock ? " disabled" : ""}>${t}</button>`;
    const pick = s.power_choices || [300], have = (fit.find(x => x.power_top) || {}).power_top || pick[0], want = pick.includes(OC.watts) ? OC.watts : have;
    const highest = `<div class="ocf"><label>Highest power limit, W<select id="oc-watts"${lock ? " disabled" : ""}>${pick.map(w => `<option value="${w}"${w === want ? " selected" : ""}>${w}${w === pick[0] ? " (normal)" : ""}</option>`).join("")}</select></label></div>` +
      (want > pick[0] ? `<div class="warn">Above 300 W the card and its power cable run hotter than NVIDIA planned for. Use strong airflow and a cable made for the load.</div>` : "");
    const change = want !== have ? btn("overrides_install", `Change to ${want} W`, "go") : "", refused = fit.some(x => x.power_refused);
    uiPaint("oc-over", $("oc-over"), `<h3>ROM overrides</h3>` + (!fit.length
      ? `<div>These overrides are made for VBIOS ${esc("92.00.A0.00.03")}. This card has ${esc(c.vbios || "an unknown version")}, so the core offset is not available.</div>`
      : c.driver_old && on < fit.length ? `<div><b class="warn">${wait ? "Installed, but the driver is too old" : "The driver is too old"}.</b> The overrides need NVIDIA driver ${s.min_driver} or newer. This computer runs ${esc(c.driver)}. Install a newer driver and restart the computer.</div>${wait ? `<div class="mbtnrow">${btn("overrides_remove", "Remove")}</div>` : ""}`
      : wait ? `<div><b class="warn">Installed, not active yet.</b> They start working when the driver next loads: restart the computer, or use Unload and then Load in the Drivers tab.</div>${highest}<div class="mbtnrow">${change}${btn("overrides_remove", "Remove")}</div>`
      : on === fit.length ? `<div><b class="ok">Active on ${on === 1 ? "1 card" : on + " cards"}.</b> They open the core offset and widen the power limit range. The card's VBIOS chip is not changed.</div>${refused ? `<div class="bad">The driver did not accept the higher power limit. The range it allows is shown under Core and power.</div>` : ""}${highest}<div class="mbtnrow">${change}${btn("overrides_remove", "Remove")}</div>`
      : `<div>Needed for the core offset and a higher power limit. The driver applies them to its own copy of the VBIOS while loading; the card's VBIOS chip is not changed. They need NVIDIA driver ${s.min_driver} or newer.</div>${highest}<div class="mbtnrow">${btn("overrides_install", fit.length === 1 ? "Install for this card" : `Install for ${fit.length} cards`, "go")}</div>`));
    const k = s.memlock || {state: "off", cards: [], obstacle: null}, can = ocCards().filter(x => k.cards.includes(x.bdf));
    const open = can.filter(x => x.mem && x.mem.writable).length, rm = btn("memlock_remove", "Remove"), again = btn("memlock_install", "Try again at the next restart");
    uiPaint("oc-lock", $("oc-lock"), `<h3>Memory clock unlock</h3>` + (k.state === "off"
      ? (k.obstacle ? `<div>Not available: ${esc(k.obstacle)}.</div>`
        : `<div>Needed to change the memory clock. A kernel module opens the card's lock at every startup, before the driver starts. Fuses and the VBIOS chip are not changed.</div><div class="mbtnrow">${btn("memlock_install", "Install", "go")}</div>`) +
        (open ? `<div class="note">The lock is still open from this startup. Turning the power off closes it.</div>` : "")
      : k.state === "waiting" ? `<div><b class="warn">Installed, not active yet.</b> Do a cold restart to open the lock.</div><div class="mbtnrow">${rm}</div>`
      : k.state === "skipped" ? `<div><b class="bad">Skipped at this startup:</b> ${esc(k.why)}.</div><div class="mbtnrow">${again}${rm}</div>`
      : k.state === "failed" ? `<div><b class="bad">The lock was not opened:</b> ${esc(k.why)}.</div><div class="mbtnrow">${again}${rm}</div>`
      : can.length && open === can.length ? `<div><b class="ok">Open on ${open === 1 ? "1 card" : open + " cards"}.</b> The memory clock can be changed below.</div><div class="mbtnrow">${rm}</div>`
      : `<div><b class="bad">Open on ${open} of ${can.length} cards.</b> The module ran, but the lock is closed now. Do a cold restart.</div><div class="mbtnrow">${rm}</div>`));
    const un = (v, u) => v === null || v === undefined ? "—" : `${v} <small>${u}</small>`, normal = c.mem_stock && c.mem_stock * s.mhz;
    const tile = (n, v, t, cls) => `<div class="card"><h3>${n}</h3><div class="bbig ${cls || ""}">${v}</div><div class="bcap"><span>${t}</span></div></div>`;
    uiPaint("oc-head", $("oc-head"), `<div class="bhead"><div><div class="bname">${esc((c.name || "GPU").replace(/^NVIDIA /, ""))}</div><div class="note"><span class="mono">${esc(c.bdf)}</span>${c.vbios ? `, VBIOS <span class="mono">${esc(c.vbios)}</span>` : ""}</div></div></div>`);
    uiPaint("oc-now", $("oc-now"), tile("Memory clock", un(m && m.mhz, "MHz"), m && !m.stable ? "not stable, do a cold restart" : normal ? `normal ${normal} MHz` : "", m && !m.stable ? "bad" : "") +
      tile("Core clock", un(c.core, "MHz"), o ? `offset ${o.cur > 0 ? "+" : ""}${o.cur} MHz` : "offset not available") +
      tile("Power", un(c.power, "W"), c.power_limit ? `limit ${c.power_limit} W` : "") + tile("Temperature", un(c.temp, "°C"), "core"));
    uiDisp($("oc-cards"), ocCards().length > 1 ? "" : "none");
    if (OC.filled !== c.bdf) {              // fields follow the card, never the poll
      OC.filled = c.bdf; const a = Object.assign({}, c.startup, c.applied);
      $("oc-offset").value = o ? Math.max(0, o.cur) : 0; $("oc-clock").value = a.clock || 0; $("oc-power").value = c.power_limit || "";
      let h = ""; for (let k = c.mem_stock || 56; k <= s.max_mult; k++) h += `<option value="${k}">${k * s.mhz}${k === c.mem_stock ? " (normal)" : ""}</option>`;
      $("oc-mult").innerHTML = h; $("oc-mult").value = String(Math.max(c.mem_stock || 0, m ? m.mult : 0));
    }
    $("oc-offset").max = max; $("oc-offset").disabled = lock || max <= 0;
    const pr = c.power_range || [], memOk = !!(m && m.writable);
    uiText($("oc-corenote"), (max > 0 ? `Offset 0 to ${max}. ` : "The offset needs the ROM overrides. ") + `Highest core clock 210 to ${c.core_max || 1410}, or 0 for no limit. Power ${pr[0]} to ${pr[1]} W.`);
    uiText($("oc-memnote"), memOk ? "A higher clock goes up in small steps with a full memory test at each. An error puts the normal clock back. A lower clock is set directly, without a test. Close programs that use the card first."
      : "Not available: this card's memory clock is locked. See Memory clock unlock above.");
    uiText($("oc-startnote"), "At startup: " + ocStart(c.startup) + ".");
    document.querySelectorAll("#tab-oc [data-oc]").forEach(b => {
      const need = /^memory/.test(b.dataset.oc) && !memOk; if (!b.closest("#oc-over, #oc-lock")) b.disabled = lock || need; });
    $("oc-mult").disabled = $("oc-sweeps").disabled = lock || !memOk;
    uiDisp($("oc-allrow"), ocCards().length > 1 ? "" : "none");
    uiPaint("oc-presets", $("oc-presets"), Object.entries(s.presets || {}).map(([n, v]) => `<span><button class="btn" type="button" data-preset="${esc(n)}" title="Offset ${v.offset}, clock ${v.clock}, power ${v.power}, memory ${v.mult * s.mhz}">${esc(n)}</button>` +
      `<button class="btn" type="button" data-unpreset="${esc(n)}" aria-label="Delete preset ${esc(n)}">×</button></span>`).join("") || `<span class="note">No presets saved.</span>`);
    uiPaint("oc-job", $("oc-job"), !job.op ? "" : `<b class="${job.running ? "warn" : job.ok ? "ok" : "bad"}">${esc(OCSAY[job.op] || job.op)}: ${job.running ? "working…" : job.ok ? "done" : "not done"}</b>` +
      (job.error ? `<div class="bad">${esc(job.error)}</div>` : "") + (job.lines || []).map(l => `<div class="note">${esc(l)}</div>`).join("")); uiDisp($("oc-job"), job.op ? "" : "none");
    uiPaint("oc-rows", $("oc-rows"), ocCards().map(x => `<tr class="${x.bdf === c.bdf ? "on" : ""}" data-bdf="${esc(x.bdf)}"><td><button class="gtbtn" type="button"><b class="mono">${esc(x.bdf)}</b> ${esc((x.name || "").replace(/^NVIDIA /, ""))}</button></td>` +
      `<td>${x.offset ? (x.offset.cur > 0 ? "+" : "") + x.offset.cur + " MHz" : "—"}</td><td>${un(x.core, " MHz")}</td><td>${pBadge(x.pstate)}</td><td>${un(x.power, "")} / ${un(x.power_limit, " W")}</td><td>${tBadge(x.temp, "core")}</td><td>${x.mem ? x.mem.mhz + " MHz" + (x.mem.writable ? "" : " (locked)") : "—"}</td>` +
      `<td>${!x.supported ? "other VBIOS" : x.driver_old && x.overrides !== "on" ? "driver too old" : {on: "active", waiting: "after restart", off: "not installed"}[x.overrides]}</td><td>${esc(ocStart(x.startup))}</td></tr>`).join(""));
    const OCW = {offset: v => `offset ${v > 0 ? "+" : ""}${v} MHz`, clock: v => +v ? `highest clock ${v} MHz` : "no clock limit", power: v => `${v} W`, mult: v => `memory ${v * s.mhz} MHz`,
      sweeps: v => `${v} memory ${v === 1 ? "test" : "tests"}`, watts: v => `up to ${v} W`, kind: v => STK[v] ? STK[v][0].toLowerCase() : v, minutes: v => stTime(v), bdf: v => v === "all" ? "every card" : v, name: v => `preset ${v}`};
    const OCF = {core: ["offset", "clock", "power"], memory: ["mult", "sweeps"], stress: ["kind", "minutes"], overrides_install: ["watts"]};
    uiPaint("oc-log", $("oc-log"), (s.log || []).slice().reverse().map(e => { const w = e.with || {}, keys = (OCF[e.op] || []).concat(ocCards().length > 1 ? "bdf" : [], "name").filter(k => w[k] !== undefined && w[k] !== null && (k !== "sweeps" || (e.lines || []).some(l => /^Testing|failed/.test(l)))), text = keys.map(k => OCW[k](w[k])).join(", "), lines = e.lines || [];
      return `<tr><td class="note">${esc((e.t || "").replace("T", " ").slice(0, 16))}</td><td>${esc(OCSAY[e.op] || e.op)}</td><td><span class="slv ${e.error ? "e" : "g"}">${e.error ? "Not done" : "Done"}</span></td><td class="wide">${lines.length ? `<details><summary>${esc(text || "Show messages")}</summary><div class="note" style="margin-top:4px">${lines.map(l => `<div>${esc(l)}</div>`).join("")}</div></details>` : esc(text)}${e.error ? `<div class="bad">${esc(e.error)}</div>` : ""}</td></tr>`; }).join("") || `<tr><td colspan="4" class="note">Nothing yet.</td></tr>`);
  }
  async function ocPoll() {
    if (OC.polling) return; OC.polling = true;
    try { const j = await gget("/api/oc"); if (j && j.cards) { OC.st = j; ocPaint(); } } finally { OC.polling = false; }
  }
  // going down is applied directly, going up is tested at every step
  const ocMemAsk = (who, mult, bdf) => {
    const now = ocCards().filter(x => x.mem && (bdf === "all" || x.bdf === bdf)).map(x => x.mem.mult), to = mult * OC.st.mhz;
    const down = now.some(m => mult < m), up = now.some(m => mult > m), risk = "Too high a clock can still crash the card; a cold restart clears it.";
    return down && !now.some(m => mult >= m) ? `Lower the memory clock of ${who} to ${to} MHz?\n\nIt is set directly, without a test.`
      : down ? `Set the memory clock of ${who} to ${to} MHz?\n\nCards that go down are set directly. The others are tested. ${risk}`
      : up ? `Raise the memory clock of ${who} to ${to} MHz?\n\nEach step is tested. ${risk}`
      : `Test the memory of ${who} at ${to} MHz?\n\nThe clock stays the same.`; };
  const ocVals = () => ({offset: +$("oc-offset").value, clock: +$("oc-clock").value, power: +$("oc-power").value, mult: +$("oc-mult").value});
  async function ocDo(op, extra) {
    const c = ocCard(), n = ocCards().length, all = n > 1 && $("oc-all").checked, who = all ? `all ${n} cards` : c.bdf, v = ocVals();
    const body = Object.assign({op, bdf: all ? "all" : c.bdf, confirm: true}, extra);
    if (op === "preset_save") { const name = prompt("Name for this preset:"); if (!name) return; Object.assign(body, v, {name}); }
    if (op === "core") Object.assign(body, v);
    if (op === "overrides_install") body.watts = +$("oc-watts").value;
    if (op === "memory") Object.assign(body, {mult: v.mult, sweeps: +$("oc-sweeps").value});
    const ask = {core: `Apply to ${who}?\n\nCore offset +${v.offset} MHz, ${v.clock ? "highest core clock " + v.clock + " MHz" : "no core clock limit"}, power limit ${v.power} W.\n\nToo high an offset can crash the card. A restart clears it.${v.power > 300 ? "\n\nMore than 300 W makes the card and its power cable run hotter. Watch the temperatures." : ""}`,
      memory: ocMemAsk(who, v.mult, body.bdf),
      overrides_install: `Install the ROM overrides for every supported card?\n\nHighest power limit: ${body.watts} W. The limit in use stays as it is until you change it under Core and power.\n\nThis adds driver option files and rebuilds the startup image, which can take a few minutes. They start working when the driver next loads.`,
      overrides_remove: "Remove the ROM overrides?\n\nThe core offset is no longer available after the driver next loads.",
      memlock_install: "Install the memory clock unlock?\n\nThis downloads about 200 MB, builds a kernel module and adds a step to the startup job. nvidia-smi is also changed to show the real memory clock. It starts working after a cold restart.\n\nIf the computer stops during that startup, the next one skips this step.",
      memlock_remove: "Remove the memory clock unlock?\n\nThe lock stays open until the power is turned off. After that the memory clock can no longer be changed.",
      stress: `Start the ${body.kind === "memory" ? "memory" : "full load"} test on ${c.bdf} for ${stTime(body.minutes || 1)}?\n\nThe card runs hot and loud during the test. If the settings are too high, the computer can crash. Save your work first.`,
      startup_on: `Apply the current settings of ${who} at every startup?\n\nIf the computer stops within two minutes of applying them, the next startup skips them.`}[op];
    if (ask && !confirm(ask)) return;
    OC.busy = true; ocPaint();
    const j = await gpost("/api/oc", body) || {error: "The console did not answer."};
    OC.busy = false; if (op === "overrides_install" && !j.error) OC.watts = 0; if (j.error) alert(j.error); if (op === "core_reset") OC.filled = "";
    await ocPoll();
  }
  $("tab-oc").addEventListener("change", ev => { if (ev.target.id === "oc-watts") { OC.watts = +ev.target.value; ocPaint(); } });
  $("tab-oc").addEventListener("click", ev => {
    const b = ev.target.closest("button"), tr = ev.target.closest("#oc-rows tr");
    if (tr) { OC.bdf = tr.dataset.bdf; ocPaint(); return; }
    if (!b || b.disabled) return;
    if (b.dataset.oc) ocDo(b.dataset.oc);
    else if (b.dataset.unpreset) ocDo("preset_delete", {name: b.dataset.unpreset});
    else if (b.dataset.preset) { const v = OC.st.presets[b.dataset.preset]; if (!v) return;
      $("oc-offset").value = v.offset; $("oc-clock").value = v.clock; $("oc-power").value = v.power; $("oc-mult").value = String(v.mult); }
  });
  $("tab-stress").addEventListener("change", ev => {
    if (ev.target.id === "stress-card") OC.bdf = ev.target.value; else if (ev.target.id === "stress-min") OC.minutes = +ev.target.value; else return; ocPaint(); });
  $("tab-stress").addEventListener("click", ev => {
    const b = ev.target.closest("button"); if (!b || b.disabled) return;
    if (b.dataset.kind) { OC.kind = b.dataset.kind; ocPaint(); }
    else if (b.id === "stress-stop") { OC.stopping = true; ocDo("stress_stop"); }
    else if (b.id === "stress-run") ocDo("stress", {bdf: ocCard().bdf, kind: OC.kind || "memory", minutes: +$("stress-min").value});
  });
  setInterval(() => { if (!document.hidden && $("tab-stress").classList.contains("on")) ocPoll(); }, 1000);
  $("tabbtn-stress").addEventListener("click", ocPoll);
  $("tab-bench").addEventListener("change", ev => { if (ev.target.id === "bench-card") { OC.bdf = ev.target.value; OC.cmp = ""; ocPaint(); } });
  $("tab-bench").addEventListener("click", ev => {
    if (ev.target.id === "bench-run" && !ev.target.disabled) { ocDo("benchmark", {bdf: ocCard().bdf}); return; }
    const tr = ev.target.closest("tr[data-run]"); if (tr && tr.previousElementSibling) { OC.cmp = tr.dataset.run; ocPaint(); }
  });
  setInterval(() => { if (!document.hidden && $("tab-oc").classList.contains("on")) ocPoll(); }, 2000);
  setInterval(() => { if (!document.hidden && $("tab-bench").classList.contains("on")) ocPoll(); }, 700);
  $("tabbtn-bench").addEventListener("click", ocPoll);
  $("tabbtn-oc").addEventListener("click", ocPoll); ocPoll();

  // ---------- System log pane (read-only) ----------
  $("tab-syslog").innerHTML = `
    <div class="card"><div class="bhead"><div><div class="bname">System log</div><div class="note" id="sl-when">Kernel, NVIDIA driver and services</div></div>
      <div class="bacts"><button class="btn on" type="button" id="sl-live" aria-pressed="true">Live updates on</button><button class="btn" type="button" id="sl-save" disabled>Download</button></div></div></div>
    <div class="bgrid slsum" id="sl-cards"></div>
    <div class="card" style="margin-top:12px"><h3>Messages</h3>
      <div class="slbar">
        <label>Show<select id="sl-level"><option value="3">Errors</option><option value="4" selected>Errors and warnings</option><option value="7">All messages</option></select></label>
        <label>From<select id="sl-source"><option value="all">Whole system</option><option value="gpu">GPU and driver</option><option value="kernel">Kernel</option><option value="console">This console</option></select></label>
        <label id="sl-bootrow">Startup<select id="sl-boot"><option value="0">Current</option></select></label>
        <label class="slfind">Search<input type="search" id="sl-find" maxlength="200" placeholder="for example Xid"></label></div>
      <div class="gtwrap slwrap" id="sl-wrap" tabindex="0" role="region" aria-label="Log messages"><table class="gtab sltab"><thead><tr><th>Time</th><th>Level</th><th>Source</th><th>Message</th></tr></thead><tbody id="sl-list"></tbody></table></div>
      <div class="bempty" id="sl-empty" style="display:none"></div>
      <div class="bhead" style="margin-top:12px"><div class="note" id="sl-sum" role="status">Loading…</div><button class="btn" type="button" id="sl-more" style="display:none">Show more</button></div></div>
    <div class="note" style="margin:10px 2px 0">Known passwords, wallets and tokens are hidden. Read a downloaded log before you share it, because it can still contain names, addresses and serial numbers.</div>`;
  const SL = {n: 200, ask: 0, st: null, live: true};
  const slLevel = l => l === null ? ["—", ""] : l <= 3 ? ["Error", "e"] : l === 4 ? ["Warning", "w"] : l === 7 ? ["Debug", ""] : ["Info", ""];
  const slDay = d => { const [y, m, x] = d.split("-").map(Number); return new Date(y, m - 1, x).toLocaleDateString("en-GB", {weekday: "long", day: "numeric", month: "long", year: "numeric"}); };
  // each figure is also a shortcut to the messages behind it
  const SLGO = {errors: ["3", "all", ""], warnings: ["4", "all", ""], faults: ["7", "gpu", "Xid"]};
  function slPaint() {
    const s = SL.st, rows = s.lines || [], b = $("sl-boot"), keep = b.value, all = s.boots || [], cur = all.find(x => String(x.n) === keep), T = s.totals;
    uiDisp($("sl-bootrow"), all.length ? "" : "none"); $("sl-level").disabled = s.kind === "file";
    if (document.activeElement !== b) {
      uiPaint("sl-boot", b, all.map(x => `<option value="${x.n}">${x.n ? `${esc(x.start || "")} to ${esc((x.end || "").slice(11))}` : "Current"}</option>`).join("") || `<option value="0">Current</option>`);
      if ([...b.options].some(o => o.value === keep)) b.value = keep; }
    uiText($("sl-when"), cur && cur.start ? (cur.n ? `Earlier startup, ${cur.start} to ${cur.end.slice(11)}` : `Current startup, since ${cur.start}`) : "Kernel, NVIDIA driver and services");
    const now = [$("sl-level").value, $("sl-source").value, $("sl-find").value].join("|"), num = v => v.toLocaleString("en-US");
    const tile = (k, name, cls, text) => `<button class="card" type="button" data-sl="${k}" aria-pressed="${k !== "warnings" && SLGO[k].join("|") === now}"><h3>${name}</h3><div class="bbig ${T[k] ? cls : ""}">${num(T[k])}</div><div class="bcap"><span>${text}</span></div></button>`;
    uiPaint("sl-cards", $("sl-cards"), !T ? "" : tile("errors", "Errors", "bad", "in this startup") + tile("warnings", "Warnings", "", "in this startup") +
      tile("faults", "GPU faults", "bad", T.faults ? `last ${esc(T.last)}` : "none reported by the driver")); uiDisp($("sl-cards"), T ? "" : "none");
    let day = "";
    uiPaint("sl-list", $("sl-list"), rows.map(r => { const [t, c] = slLevel(r.level), full = /^\d{4}-\d\d-\d\d \d/.test(r.when || ""), d = full ? r.when.slice(0, 10) : "", head = d !== day ? `<tr class="slday"><td colspan="4">${esc(slDay(d))}</td></tr>` : ""; day = d;
      return head + `<tr><td class="t">${esc(full ? r.when.slice(11) : r.when || "")}</td><td><span class="slv ${c}">${t}</span></td><td class="who" title="${esc(r.from)}">${esc(r.from)}</td><td class="msg mono">${esc(r.text)}${r.times ? `<span class="slx">${r.times} times</span>` : ""}</td></tr>`; }).join(""));
    uiDisp($("sl-wrap"), rows.length ? "" : "none"); uiDisp($("sl-empty"), rows.length ? "none" : "");
    uiPaint("sl-empty", $("sl-empty"), rows.length ? "" : `<b>${s.error || s.late ? "No messages to show" : "Nothing found"}</b>${esc(s.error || (s.late ? "The search took too long. Choose fewer messages." : s.note || "No messages match these choices."))}`);
    uiText($("sl-sum"), rows.length ? [s.note, `${num(rows.length)} ${rows.length === 1 ? "entry" : "entries"}, newest first${s.more ? ". More are available." : "."}`, s.late ? "The search took too long and stopped early." : ""].filter(Boolean).join(" ") : "");
    uiDisp($("sl-more"), s.more && SL.n < 2000 ? "" : "none"); $("sl-save").disabled = !rows.length; slLive();
  }
  function slLive() {
    const old = $("sl-boot").value !== "0", b = $("sl-live"), on = SL.live && !old;
    b.disabled = old; uiCls(b, "btn" + (on ? " on" : "")); uiAttr(b, "aria-pressed", String(on)); uiText(b, on ? "Live updates on" : "Live updates off");
  }
  async function slLoad(fresh) {
    if (!fresh && SL.busy) return; const id = ++SL.ask; SL.busy = true;
    const q = new URLSearchParams({level: $("sl-level").value, source: $("sl-source").value, boot: $("sl-boot").value || "0", find: $("sl-find").value, count: SL.n});
    const from = Date.now(), j = await gget("/api/syslog?" + q); if (id !== SL.ask) return;      // a newer choice is on its way
    SL.busy = false; SL.next = Date.now() + 10 * (Date.now() - from);        // a slow log is asked less often
    if (j) { SL.st = j; slPaint(); } else uiText($("sl-sum"), "The console did not answer.");
  }
  const slOn = () => !document.hidden && $("tab-syslog").classList.contains("on");
  const slNew = () => { SL.n = 200; $("sl-wrap").scrollTop = 0; slLoad(true); };
  $("tab-syslog").addEventListener("change", ev => { if (/^sl-(level|source|boot)$/.test(ev.target.id)) slNew(); });
  $("sl-find").addEventListener("input", () => { clearTimeout(SL.wait); SL.wait = setTimeout(slNew, 350); });
  $("sl-cards").addEventListener("click", ev => { const b = ev.target.closest("[data-sl]"); if (!b) return;
    const [l, f, w] = b.getAttribute("aria-pressed") === "true" ? ["4", "all", ""] : SLGO[b.dataset.sl]; $("sl-level").value = l; $("sl-source").value = f; $("sl-find").value = w; slNew(); });
  $("sl-live").onclick = () => { SL.live = !SL.live; slLive(); if (SL.live) slLoad(true); };
  $("sl-more").onclick = () => { SL.n = Math.min(2000, SL.n * 3); slLoad(true); };
  $("sl-save").onclick = () => {
    const a = document.createElement("a"), text = SL.st.lines.map(r => [r.when, slLevel(r.level)[0], r.from + ":", r.text + (r.times ? ` (${r.times} times)` : "")].join(" ")).join("\n") + "\n";
    a.href = URL.createObjectURL(new Blob([text], {type: "text/plain"})); a.download = "system-log.txt"; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 5000); };
  // only the current startup gets new messages; reading further down or selecting text is left alone
  setInterval(() => { if (slOn() && SL.live && $("sl-boot").value === "0" && Date.now() > (SL.next || 0) && $("sl-wrap").scrollTop < 5 && !String(getSelection())) slLoad(); }, 3000);
  $("tabbtn-syslog").addEventListener("click", () => slLoad(true)); if ($("tab-syslog").classList.contains("on")) slLoad(true);

  // ---------- HBM topology pane (read-only: fuse shadows + CFG1 map) ----------
  $("tab-hbm").innerHTML = `
    <div class="card"><div class="bhead"><div><div class="bname">HBM Topology</div><div class="note" id="hbm-head">Loading…</div></div><div class="note" id="hbm-ts"></div></div></div>
    <div id="hbm-main" style="display:none">
      <div class="tiles" id="hbm-tiles"></div>
      <div class="card" style="margin-top:12px"><h3>Chip map</h3>
        <div class="legend"><span><i class="sw on"></i>active</span><span><i class="sw off"></i>half of the stack is off</span><span><i class="sw"></i>switched off</span><span><i class="sw dead"></i>defective</span></div>
        <div id="hbm-die"></div></div>
      <div class="card" style="margin-top:12px"><h3>Link and load</h3><div id="hbm-strip"></div></div>
      <div class="card" style="margin-top:12px"><h3>Memory stacks</h3>
        <div class="gtwrap"><table class="gtab still"><thead><tr><th>Stack</th><th>State</th><th>Partitions</th><th>Controllers</th><th>How this is known</th></tr></thead><tbody id="hbm-rows"></tbody></table></div>
        <details class="how"><summary>Technical details</summary><div id="hbm-tech"></div></details></div>
    </div>
    <div class="note" style="margin:10px 2px 0">Read-only. The reading method comes from <a href="https://github.com/matstatman/hbmmon" target="_blank" rel="noopener" style="color:var(--accent)">matstatman/hbmmon</a> (MIT).</div>`;
  let hbmTimer = null;
  const HBMST = {active: ["var(--ok)", "active", "g"], degraded: ["var(--warn)", "half off", "w"],
                 harvested: ["var(--muted-foreground)", "off", ""], defective: ["var(--bad)", "defective", "e"]};
  function hbmFail(html) { uiPaint("hbm-head", $("hbm-head"), html); uiText($("hbm-ts"), ""); uiDisp($("hbm-main"), "none"); }
  async function renderHbm() {
    const sel = selBdf();
    let j;
    try {
      j = await jget("/api/hbm" + (sel ? "?bdf=" + encodeURIComponent(sel) : ""));
    } catch (e) { hbmFail(`<span class="warn">The console did not answer: ${esc(String(e))}</span>`); return; }
    if (j.error) {
      hbmFail(`<span class="warn">${esc(j.error)}</span>` + (j.tried ? `<div class="mono">${esc(j.tried.join(" · "))}</div>` : ""));
      return;
    }
    uiDisp($("hbm-main"), "");
    const sm = j.smi || {}, st = j.stats || {}, stacks = j.stacks || [], hex = v => "0x" + (v >>> 0).toString(16);
    const known = v => v !== null && v !== undefined;
    uiPaint("hbm-head", $("hbm-head"), `<span class="mono">${esc(j.bdf)}</span>${sm.name ? ", " + esc(sm.name.replace(/^NVIDIA /, "")) : ""}${j.ga100 ? "" : `, <span class="warn">not a GA100 card</span>`}`);
    uiText($("hbm-ts"), `Updated ${String(j.ts || "").slice(11)}`);
    // The chip only refreshes its latched memory temperatures while the driver
    // runs, so without a driver there is no reading to show.
    const temp = x => sm.name && known(x.temp) ? x.temp : null;
    const temps = stacks.map(temp).filter(known), smN = (j.tpc_live || []).reduce((a, b) => a + b, 0) * 2, cap = j.capacity || {};
    const tile = (n, v, t, cls) => `<div class="card"><h3>${n}</h3><div class="bbig ${cls || ""}">${v}</div><div class="bcap"><span>${t}</span></div></div>`;
    uiPaint("hbm-tiles", $("hbm-tiles"), tile("Memory", known(cap.live_mem_gb) ? `${cap.live_mem_gb} <small>GB</small>` : "—", known(cap.live_mem_gb) ? "on the active stacks" : esc(cap.mem_note || "cannot be determined for this card")) +
      tile("Active stacks", `${stacks.filter(x => x.state === "active").length} <small>of ${stacks.length}</small>`, `${(j.live_fbpas || []).length} of 24 memory controllers`) +
      tile("Hottest stack", temps.length ? `${Math.max(...temps)} <small>°C</small>` : "—", temps.length ? `coolest ${Math.min(...temps)} °C` : "shown while the driver is loaded") +
      tile("Compute units", `${smN} <small>of 128 SM</small>`, `${smN * 64} CUDA cores`));
    const byL = Object.fromEntries(stacks.map(x => [x.letter, x]));
    const stackBox = L => {
      const x = byL[L]; if (!x) return "";
      const [col, lbl, cls] = HBMST[x.state] || HBMST.harvested, dead = new Set(x.dead_fbps || []), t = temp(x);
      return `<div class="hst" style="--st:${col}"><div class="top"><b>Stack ${L}</b><span class="slv ${cls}">${lbl}</span></div>` +
        (x.state === "defective" ? "" : `<div class="big">${known(t) ? `${t} <small>°C</small>` : "—"}</div>`) +
        `<div class="sub">${(x.fbp || []).map(f => dead.has(f) ? `<i>FBP${f}</i>` : `FBP${f}`).join(", ")}</div></div>`;
    };
    const gpcBox = i => {
      const gs = (j.gpc_def >> i) & 1 ? "defective" : (j.gpc_dis >> i) & 1 ? "harvested" : "active", on = gs === "active";
      // tpc word = remove-only bitmask of DEAD TPCs: one cell per TPC
      const mask = (j.tpc[i] >>> 0) & 0xFF;
      return `<div class="hgpc"${on ? "" : ` style="border-color:${HBMST[gs][0]}"`}><div><b>GPC${i}</b><span class="note">${on ? `${j.tpc_live[i]} of 8` : HBMST[gs][1]}</span></div>` +
        `<div class="cells">${Array.from({length: 8}, (_, k) => { const d = (mask >> k) & 1; return `<i class="${!on ? "" : d ? "dead" : "on"}" title="TPC${k}: ${!on ? "off" : d ? "not in use" : "on"}"></i>`; }).join("")}</div></div>`;
    };
    uiPaint("hbm-die", $("hbm-die"), `<div class="hdie"><div class="hcol">${["A", "B", "E"].map(stackBox).join("")}</div>` +
      `<div class="hchip"><div><b>GA100</b><span class="note">${known(st.gpu_t) ? `core ${Math.round(st.gpu_t)} °C` : ""}</span></div><div class="hgpcs">${[0, 4, 1, 5, 2, 6, 3, 7].map(gpcBox).join("")}</div></div>` +
      `<div class="hcol">${["C", "D", "F"].map(stackBox).join("")}</div></div>`);
    const kb = v => !known(v) ? "—" : v >= 1e6 ? (v / 1e6).toFixed(1) + " GB/s" : v >= 1000 ? (v / 1000).toFixed(1) + " MB/s" : Math.round(v) + " KB/s", pct = v => known(v) ? Math.round(v) + "%" : "—";
    uiPaint("hbm-strip", $("hbm-strip"), !sm.name && !known(st.gpu_u) ? `<div class="note">Shown while the NVIDIA driver is loaded.</div>`
      : `<div class="bcond" style="grid-template-columns:repeat(auto-fit,minmax(140px,1fr))">${[["PCIe link", known(st.pcie_g) && known(st.pcie_w) ? `Gen${st.pcie_g} x${st.pcie_w}` : "—"], ["To / from the card", `${kb(st.pcie_rx)} / ${kb(st.pcie_tx)}`], ["Core load", pct(st.gpu_u)], ["Memory load", pct(st.mem_u)],
        ["Memory used", known(st.mem_used) && known(st.mem_total) ? `${(st.mem_used / 1024).toFixed(1)} of ${Math.round(st.mem_total / 1024)} GB` : "—"], ["Power", known(st.pwr) ? `${Math.round(st.pwr)} W` + (known(st.pwr_lim) ? ` of ${Math.round(st.pwr_lim)} W` : "") : "—"]].map(([k, v]) => `<div><b>${esc(v)}</b><span>${k}</span></div>`).join("")}</div>`);
    // What a read-only look can prove about each stack; a gap is named, never hidden.
    const PRES = {"responding": "Its controllers answer", "dark-harvested": "No answer. A read-only check cannot tell if memory is fitted", "dark-defective": "No answer, and marked defective in the fuses"};
    uiPaint("hbm-rows", $("hbm-rows"), stacks.slice().sort((a, b) => a.letter < b.letter ? -1 : 1).map(x => { const [, lbl, cls] = HBMST[x.state] || HBMST.harvested, live = x.live_fbpas || [], dead = x.dead_fbpas || [];
      return `<tr><td><b>${esc(x.letter)}</b></td><td><span class="slv ${cls}">${lbl}</span></td><td>${(x.fbp || []).map(f => "FBP" + f).join(", ")}</td><td>${live.length ? live.join(", ") + (dead.length ? `, off: ${dead.join(", ")}` : "") : dead.length ? `off: ${dead.join(", ")}` : "—"}</td>` +
        `<td class="wide">${PRES[x.presence || (live.length ? "responding" : "")] || "Unknown"}${x.identity ? `. ${esc(x.identity)}` : ""}</td></tr>`; }).join(""));
    uiPaint("hbm-tech", $("hbm-tech"), `<div>Chip ID <span class="mono">${hex(j.chipid)}</span>, read through ${esc(j.source)}.${cap.mem_basis ? ` Memory size from: ${esc(cap.mem_basis)}.` : ""}${sm.mem_total_mib ? ` The driver reports ${Math.round(sm.mem_total_mib / 1024)} GB.` : ""}</div>` +
      `<div class="mono">FBP off ${hex(j.fbp_dis)}, defective ${hex(j.fbp_def)}. GPC off ${hex(j.gpc_dis)}, defective ${hex(j.gpc_def)}. NVLink off ${hex(j.nvl_dis)}, defective ${hex(j.nvl_def)}. PCIe lanes in fuses ${esc(j.pcie_lanes_on)} of 16, Gen3 fuse ${j.gen3_dis ? "set" : "clear"}.</div>` +
      (stacks.some(x => !x.identity) ? `<div>The maker and serial number of the memory cannot be shown, because reading them needs writes to the card.</div>` : ""));
  }
  // near-realtime while the tab is visible; reads are ~40 ioctls + one
  // nvidia-smi, negligible load, zero writes — safe with the miner running
  function hbmStart() {
    if (!hbmTimer) {
      renderHbm();
      hbmTimer = setInterval(() => { if (!document.hidden) renderHbm(); }, 2000);
    }
  }

  window.__onTabChange = name => {
    if (gmonTimer) { clearInterval(gmonTimer); gmonTimer = null; }
    if (hbmTimer) { clearInterval(hbmTimer); hbmTimer = null; }
    if (name === "gpu") { renderGpu(); gmonStart(); }
    if (name === "hbm") { hbmStart(); }
    if (name === "glitch") { loadLayout(); loadGpus(); }
  };
  // a page opened on one of these tabs ran switchTab before this hook
  // existed, so its live readings are started here
  if (["#gpu", "#hbm"].includes(location.hash)) window.__onTabChange(location.hash.slice(1));

  const savedMs = +(localStorage.getItem("ga100.pollMs") || "0");
  document.getElementById("pollsel").value = String(savedMs);
  // P1 mode shell: read the persisted mode once at boot, next to the other
  // boot reads. Absent key => simple AND the first-visit chooser (no nagging
  // later: the chooser only ever opens from this one null check).
  /* shared status strip: follows every renderMeta() update */
  function renderNewStatus(){
    if (typeof D === "undefined" || !D) return;
    const set = (id,t) => { const e = document.getElementById(id); if (e) e.textContent = t; };
    const name = {"0x20c2": "CMP 170HX", "0x20b5": "A100 80GB PCIe"}[String(D.device).toLowerCase()] || "GA100 card";
    set("nsCard", D.serial ? name + " · serial " + D.serial : name);
    set("nsCardSub", D.bdf + ((D.driver && D.driver !== "none" && D.driver !== "null")
      ? " · driver " + D.driver : " · no driver attached"));
    set("nsChip", (D.vendor || "") + ":" + (D.device || "") + " rev " +
      String(D.revision || "").replace(/^0x/i, "").toUpperCase());
    set("nsDriver", (D.driver && D.driver !== "none" && D.driver !== "null")
      ? "NVIDIA " + D.driver : "Unloaded — ready for raw access");
  }
  const _origRenderMeta = renderMeta;
  renderMeta = function(){ _origRenderMeta(); renderNewStatus(); };
  const savedMode = localStorage.getItem("ga100.mode");
  applyMode(savedMode === "advanced" ? "advanced" : "simple");
  if (savedMode === null || savedMode === undefined) openModeChooser();
  populateGpuSel();
  fullDump().then(() => {
    fetchLive(true);
    if (savedMs > 0) heavyTimer = setInterval(() => fetchLive(true), savedMs);
  });
})();
"""


def build_html(payload, live):
    """Build the console HTML. `payload` is a dump dict (static) or a seed/stub
    (live). `live` selects the fetch layer + live bar."""
    livebar = LIVEBAR if live else ""
    liveboot = LIVEBOOT if live else ""
    # escape </ so a dump string (dmesg, lspci, serial) can never break out
    # of the <script type="application/json"> block; JSON.parse is unaffected.
    # ensure_ascii=False: the page is served as UTF-8 (meta charset=utf-8),
    # so non-ASCII stays REAL characters — with the default ascii-only
    # encoding the payload carried literal \uXXXX sequences that leaked into
    # any surface that reads the JSON's text raw (task-197 pill audit).
    # U+2028/2029 stay escaped: valid JSON, but history shows they break
    # string handling in older JS tooling.
    def _pjson(obj):
        return (json.dumps(obj, separators=(",", ":"), ensure_ascii=False)
                .replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
                .replace("</", "<\\/"))
    # task 221b: the __ADVANCED__ recipe embed was removed — the master
    # burn plan renders from GET /api/master_plan (221a single source).
    # task 41: chain-1 FF field catalog for the page's per-die derivation —
    # the SAME FF_FIELDS the server's plane gate uses (service.py is the
    # single source; lazy import because service imports gui at module
    # level). Entries: [name, global_bit_start, width].
    from .service import FF_FIELDS, NEVER_WRITE
    # a fixed list: shown whether or not the card can be read
    payload_json = _pjson({"never_write": NEVER_WRITE, **payload})
    ffcatalog_json = _pjson(FF_FIELDS.get(1, []))
    return (HTML.replace("__PAYLOAD__", payload_json)
                .replace("__FFCAT__", ffcatalog_json)
                .replace("__LIVEBAR__", livebar)
                .replace("__LIVEBOOT__", liveboot))


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(
        prog="ga100vfi.console.gui",
        description="Generate the GA100 Fuse Console HTML (static or live seed)")
    ap.add_argument("dump", nargs="?", help="dump.json or dir (static mode, or live seed)")
    ap.add_argument("out", nargs="?", help="output html path")
    ap.add_argument("--live", action="store_true",
                    help="live mode (fetches /api/live, /api/full)")
    ap.add_argument("--stub", action="store_true", help="live mode with empty seed")
    a = ap.parse_args(argv)

    if a.live:
        payload = dict(STUB) if (a.stub or not a.dump) else load_dump(a.dump)
        payload["live"] = True
        out = a.out or "ga100_fuse_live.html"
    else:
        if not a.dump:
            ap.error("static mode needs a dump path")
        payload = load_dump(a.dump)
        out = a.out or "ga100_fuse_dump_gui.html"

    html = build_html(payload, a.live)
    with open(out, "w") as f:
        f.write(html)
    print(f"wrote {out} ({os.path.getsize(out)} bytes, "
          f"{'live' if a.live else 'static'} mode, seed rows={payload.get('row_count', 0)})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
