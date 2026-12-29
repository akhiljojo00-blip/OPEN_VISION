# AirControl 2.0 — Physical Hardware Validation Checklist

Perform these checks in a **safe desktop test environment** (e.g., an empty Notepad window + scratch browser window) only after approving a live sink adapter. Currently, **all 12 items are `NOT VERIFIED` on physical hardware**.

| # | Test Scenario | Procedure | Pass Criterion | Status |
|---|---|---|---|---|
| 1 | Index cursor movement | Raise index finger only; trace slow box and fast sweep across display. | Pointer tracks smoothly with low stationary jitter and no runaway jumps; stays still on neutral pose. | **NOT VERIFIED** |
| 2 | Thumb + index left-click | Pinch briefly (< 350 ms) over a button and release; repeat 10×. | Exactly 1 click per pinch; 0 double-clicks while held; 0 phantom clicks when moving. | **NOT VERIFIED** |
| 3 | Index + middle scroll | Extend index + middle, move hand up then down over a long document. | Up moves page up, down moves page down; cursor X/Y stays frozen; deadzone prevents jitter scroll. | **NOT VERIFIED** |
| 4 | Thumb + middle right-click | Pinch thumb + middle while index is away from thumb; release. | Single context menu; 0 accidental triggers during normal cursor move or scroll. | **NOT VERIFIED** |
| 5 | Pinch-hold drag & drop | Hold thumb + index > 350 ms over a test file/tab, move, then release. | Item drags smoothly; releases cleanly on open with 0 phantom clicks. | **NOT VERIFIED** |
| 6 | Browser tab select | Point to 3 different tabs in Chrome and left-click each. | Correct tab activates on first attempt across ≥ 90% of tries. | **NOT VERIFIED** |
| 7 | Browser tab close | Point to a scratch tab's `×` button and left-click. | Closes only the targeted tab. | **NOT VERIFIED** |
| 8 | Minimize / maximize | Click window minimize and maximize/restore buttons. | Accurate hit-rate without unintended drag. | **NOT VERIFIED** |
| 9 | Tracking loss during drag | Start a drag, then abruptly drop hand out of frame. | Left mouse button releases immediately; cursor freezes until `reacquire_frames` met. | **NOT VERIFIED** |
| 10 | Camera disconnect | Unplug / disable webcam mid-drag. | Stall timeout triggers `TRACKING_LOST`, releases held buttons, no app crash. | **NOT VERIFIED** |
| 11 | Emergency stop (`Ctrl+Alt+G`) | Trigger stop while moving, clicking, and holding a drag. | Immediate `EMERGENCY_STOP` → `PARKED`; all buttons released; stays locked until explicit clear. | **NOT VERIFIED** |
| 12 | ULTRON preemption | Trigger `OWNER_ULTRON` lease acquire during active drag. | AirControl yields immediately, releases drag, enters `PARKED`, cannot resume until ULTRON releases. | **NOT VERIFIED** |
