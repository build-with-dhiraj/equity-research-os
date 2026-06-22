# STATE — News & Results Refresh Loop kill-switch

This file is the **kill-switch** for the news/results refresh loop (Phase 4+).

## How it works

`71_refresh_orchestrator.py` and the Phase-5 LaunchAgent read this file **before doing
anything**. If the loop-control block below contains the bare line:

```
loop-pause-all
```

…on its own line (not inside a code fence, not commented with `#`), the orchestrator
**no-ops and exits 0** with a clear message. Remove (or comment out) that line to resume.

This is the single, documented toggle. There is intentionally only one switch — flip it
and the entire automated loop stops; the dashboard, dossiers, and Sheet are never touched
while it is paused.

## Loop control

<!--
To PAUSE the loop, move the `loop-pause-all` line OUT of this comment so it is a bare,
active line in this section. To RESUME, move it back inside this comment (or delete it).
The orchestrator scans for an *active* (uncommented, un-fenced) `loop-pause-all` line.
-->

<!-- loop-pause-all -->

_Status: **RUNNING** (no active `loop-pause-all` line)._
