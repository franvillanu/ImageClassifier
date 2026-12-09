# SPEC-002 — Slideshow floating controls

Status: active · Code: `slideshow/settings_dialog.py`, `slideshow/player.py` (`reveal_controls`, `_hide_controls`, `_update_fullscreen_control`, `eventFilter`, `rotate_current`), `slideshow/surface.py`
Tests: `tests/test_spec_slideshow_controls.py`

## Problem (observed)

In the slideshow, any interaction with the floating control bar caused complete repaints of the window.

## Requirements

| ID | Requirement | Why |
|---|---|---|
| SC-1 | Mouse movement while the controls are already visible does no widget work: no show, raise, icon or visibility change, so no control or window repaint. It only restarts the auto-hide timer. | `eventFilter` calls `reveal_controls()` on every `MouseMove`. Each call raised the bar and re-set the fullscreen icon, repainting the player window and every control on every mouse move, over a GL surface that recomposes the whole window. |
| SC-2 | The first movement after the controls were hidden shows them once (bar, close button in fullscreen, cursor) and starts the auto-hide timer. | The reveal itself is the one legitimate change. |
| SC-3 | The fullscreen/restore icon and the close button are only touched when the window mode actually changes. | `setIcon` and `raise_` repaint even when nothing changed. |
| SC-4 | After auto-hide, the next movement reveals again (SC-2 path is not skipped by the fast path of SC-1). | Guards the optimisation against leaving the controls stuck hidden. |
| SC-5 | (2026-12-09) The first time the controls hide after the slideshow starts they do so after 1.5 s; afterwards (each reveal by mouse or key) the delay is the usual 3 s. | User request: the bar lingered too long when the slideshow opens. |
| SC-6 | (revised 2026-12-09) Leaving fullscreen (button, F11, double-click or the settings dialog) always shows a window clearly smaller than the screen: if the window Qt restores is as large as the available screen area (it does when the slideshow was opened already fullscreen, since it never had a normal size), it is resized to at most 1280x820 (and 80% of the available area) and centred, fully on screen. A window that already has a smaller normal size keeps it. | User report: the exit button seemed to do nothing. Measured in the real app (2560x1440 @150%): after leaving fullscreen the window was state NoState but 2559x1439 at (7, 30), bottom edge off screen, no resize event and the same layout, so it looked unchanged. The earlier hypothesis (state change inside the click) was falsified: the click and toggle ran fine. |

| SR-1 | Pressing R during the slideshow rotates the photo on screen 90° clockwise (to the right); each press adds 90° (0, 90, 180, 270, back to 0). Playback state and the photo's progress are unchanged. | User request: fix sideways photos while watching without stopping the show. |
| SR-2 | The rotation is temporary: it belongs to that photo for the current slideshow only (it comes back rotated if the photo is shown again in the same run) and is never written to the file, to the classifier's per-photo rotation or to the config. A new slideshow starts unrotated. | "Temporarily": watching must never modify the user's photos. |
| SR-3 | A rotated photo is fitted with its rotated proportions (a landscape photo turned 90° is fitted as portrait), and the rotation survives the switch from preview to full-resolution frame. | Otherwise the pan/zoom would fit the unrotated size and crop or letterbox wrongly, or the rotation would be lost when the sharper frame arrives. |
| SR-4 | R appears in the slideshow settings shortcut sheet and in the Help shortcut list, in English and Spanish. | A shortcut nobody can discover does not exist for the user. |
| SV-1 | A slideshow setting "New zoom and pan when going back to a photo" (off by default, saved with the other slideshow settings, older configs load with it off) controls revisits. | User request: see the same photo with different zooms and panning when going back and forth. Off by default keeps the existing behaviour. |
| SV-2 | With the setting on, going back or forward to a photo already shown in this slideshow plays it with a different motion effect than last time; the photo itself, its rotation (SR-2) and the order are unchanged. | A revisit that repeats the same effect would not show anything new. |
| SV-3 | With the setting off, a revisited photo replays the motion it had (previous behaviour). | No change for users who do not opt in. |
| SX-1 | Closing the slideshow (Esc, the close button, the window's close) on a photo other than the one it started on selects and shows that photo in the classifier. | User request: exit on photo X lands on X, not on the photo the slideshow was launched from. Replaces the earlier rule "Escape returns to the unchanged classifier selection". |
| SX-2 | Closing on the same photo it started on, or before any photo was shown, leaves the classifier exactly as it was (selection, zoom, pan). | Nothing to move to; reloading would throw away the user's zoom. |
| SP-1 | (revised 2026-11-25) During the slideshow Shift+←/→/↑/↓ and Ctrl+←/→ pan the photo smoothly (Ctrl+↑/↓ zoom, SZ-7), like scrolling (Ctrl+→ shows more of the right side, so the photo moves left; Shift+↓ more of the bottom): a tap glides it by 5% of the window over about half a second (time constant 0.16 s), holding moves it continuously at 0.4 of the window per second, and it eases to a stop on release (also when Ctrl is released first). Mouse drag, wheel zoom and Backspace keep the quicker 0.07 s follow. Movement is updated every frame, never in jumps; key auto-repeat is ignored. Playback and the motion effect keep running. | User request: look around a photo while it plays; first version moved in 10% jumps per key repeat, which the user found jerky. 2026-11-25: "the shift+arrow positioning is also a bit abrupt": ease 0.07 s → 0.16 s and hold speed 0.5 → 0.4 window/s. |
| SP-2 | The pan never moves the photo more than half its displayed size away from where the motion puts it, so at least half of it stays on screen. | Unlimited panning would push the photo off screen and leave a black window. |
| SP-3 | The pan is temporary: it resets when the next photo (or the same photo again) is presented, survives the full-resolution frame and R rotation, and is never saved. | Each slide starts framed by its motion; a pan is a momentary look. |
| SP-4 | Ctrl+arrows appear in the slideshow settings shortcut sheet and in the Help list, in English and Spanish. | Discoverability, as SR-4. |
| SP-5 | (revised 2026-11-10, again) Shift+←/→/↑/↓ pan in all four directions with the same speed, glide, limit, reset and release rules as Ctrl+←/→; Ctrl+↑/↓ do not pan, they zoom (SZ-7). The shortcut sheet and Help show Shift with all four arrows and Ctrl with ←→. | User decision: one-handed use with the right Shift / right Ctrl next to the arrows; Shift+arrows = move (as in the classifier), Ctrl+↑/↓ = zoom (Ctrl means zoom, as Ctrl+wheel). Replaces the same-day version where Shift+↑/↓ zoomed. |
| SP-6 | (revised 2026-11-26) The pan and zoom glide is advanced when each frame is drawn, in whole screen refresh periods (1 / the screen's refresh rate), never by the raw measured time between paints: frames painted once per refresh move by identical steps even when the paint times wobble by a few ms; a dropped refresh moves two steps; an extra paint inside the same refresh does not move. Animated time stays within half a refresh of real time, so the speed is exact on average. A separate timer only asks for the next frame. | User reports: "moving with arrow is flickering and stuttering", then "it still stutters with shift+arrows, specially up and down". Measured (real GL fullscreen 3840×2160 @60 Hz, real keys): paints arrive every 16.67 ms on average but individual intervals ranged 9.2–24.4 ms, and steps proportional to them ranged 5.2–14.3 px for a 9.5 px mean, while the screen shows frames at a fixed 16.67 ms. |
| SZ-1 | During the slideshow the mouse wheel zooms the photo in and out smoothly (Ctrl+wheel does the same): one notch changes the zoom by ×1.25, trackpads proportionally, eased over several frames, between 0.5× and 5× (1× is the normal framing; below 1× see SZ-8). Playback and the motion effect keep running. | User request. Plain wheel like the classifier and common photo viewers; the wheel has no other job in the slideshow and an accidental zoom is temporary (SZ-3). Ctrl+wheel accepted because users try it. |
| SZ-2 | Zooming keeps the point under the mouse pointer under the pointer (within the pan limit). | Zooming into what you are looking at, not into the middle of the screen. |
| SZ-3 | The zoom is temporary: it resets to 1× when the next photo (or the same photo again) is presented, survives R rotation and the full-resolution frame, and is never saved. | Same lifetime as the pan (SP-3). |
| SZ-4 | Zoom and Ctrl/Shift+arrow panning combine; the pan limit grows with the zoom (half the zoomed size), so a zoomed photo can be explored edge to edge. | At 5× the old half-window limit would hide most of the photo. |
| SZ-5 | The mouse wheel zoom appears in the slideshow shortcut sheet and in Help, in English and Spanish. | Discoverability, as SR-4/SP-4. |
| SM-1 | Pressing the left mouse button on the photo and dragging moves it 1:1 with the pointer (closed-hand cursor while dragging), within the pan limit (SZ-4); it combines with wheel zoom and Ctrl/Shift+arrows. Playback continues. | User request: move freely with the mouse. |
| SM-2 | A click without movement changes nothing, double-click still toggles fullscreen, and dragging only starts on the photo (the control bar's buttons work as before). | The mouse already has meanings in the slideshow; none may break. |
| SM-3 | Moving the photo by dragging follows the same lifetime as the other view changes: reset on the next photo, never saved (SP-3). | Consistency with the keys and the wheel. |
| SM-4 | Dragging appears in the slideshow shortcut sheet and in Help, in English and Spanish. | Discoverability. |
| SV-4 | Backspace (or 0) brings the photo back to its normal framing: zoom 1× and no pan, gliding there over a few frames, without pausing; it also ends a drag or a held pan key. It is listed in the shortcut sheet and Help (EN/ES). | User request: a way back to the initial zoom. Backspace already means "fit" in the classifier; 0 is the common reset-zoom key in viewers. |
| SZ-6 | (revised 2026-11-25) `+` / `−` (main keyboard or numpad, with or without Ctrl; `=` counts as `+`) zoom in / out toward the centre of the screen within 0.5×–5× (SZ-8), with the soft keyboard glide of SZ-9: a tap changes the zoom by ×1.1, holding zooms continuously. Ctrl+0 resets like 0 and Backspace (SV-4). Shift+arrows and Ctrl+←/→ keep panning (Ctrl+↑/↓ zoom, SZ-7). Listed in the shortcut sheet and Help (EN/ES). | User request for keyboard zoom. Standard: Ctrl+`+`/`−` and Ctrl+0 (browsers, Windows Photos, Office, the app's own editor); plain `+`/`−` in photo viewers. Arrows stay for moving. Step softened from ×1.25 per press (SZ-9). |
| SZ-7 | (revised 2026-11-25) Ctrl+↑ zooms in and Ctrl+↓ zooms out toward the centre of the screen, within 0.5×–5× (SZ-8), exactly like `+` / `−` (SZ-6, SZ-9); the pan does not move. Plain ↑/↓ still change the speed, and Shift+↑/↓ pan. Shown in the shortcut sheet and Help (EN/ES) next to `+` / `−`. | User request: zoom with one hand from the arrow keys. Ctrl chosen over Shift because Ctrl+wheel / Ctrl + / − already mean zoom; Shift+arrows stay movement, as in the classifier. |
| SZ-8 | (revised 2026-11-25) The zoom can go below the normal framing: the wheel, `−` and Ctrl+↓ keep zooming out past 1× down to 0.5× (the photo at half its fitted size, centred, black around it), so wheel notches from the normal view reach 0.8×, 0.64×, 0.512×, then stop at 0.5×, and nothing goes lower (keys get there in smaller steps, SZ-9). Backspace / 0 still return to 1× (SV-4), and the pan limit keeps being half the zoomed size (SZ-4). | User request: "allow zoom out a bit more, at least 2 times outwards; now we always stop on fit". |
| SZ-9 | (2026-11-25) Keyboard zoom (`+` / `−`, Ctrl+↑/↓) glides softly, the way the arrow-key pan does (SP-1): a tap moves the zoom target by ×1.1 and the photo eases there over about half a second (time constant 0.16 s, versus 0.07 s for the wheel); holding the key zooms continuously at ×1.8 per second, updated every frame, and eases to a stop on release (also when Ctrl is released first). Key auto-repeat is ignored. The wheel is unchanged (SZ-1). | User report: "during slide show the ctrl+arrow to make zoom is a bit too aggressive, the jump has to be smoother so the user enjoys the image". Measured in code: one press was ×1.25 reached in ~0.2 s, and auto-repeat (~30/s) stacked a ×1.25 per repeat, so holding went 1×→5× in about a quarter of a second. |
| SX-3 | When the slideshow closes on photo X, the classifier already shows X at the moment the slideshow window disappears: the slideshow hands over the frame it is showing (unrotated), which the classifier displays and *renders* before the slideshow window hides; the full resolution follows as usual. No frame of the previous photo is shown. | User report: on exit the old photo was visible first and then changed to X. The switch happened after the window closed and X still had to be decoded. |
| SD-1 | In the slideshow settings dialog the keyboard shortcuts are hidden by default behind a single "Keyboard shortcuts" row with a chevron, so the dialog opens at its compact size. | User request: the dialog was too tall. |
| SD-2 | (revised 2026-11-09) Opening the row reveals a side panel to the right of the settings; closing hides it. The width animates (about 180 ms, ease-out) and the dialog's width follows it; the settings column keeps its width and the dialog's height does not change; the chevron turns half a turn (points left while open). Closing ends with the panel hidden and the dialog at its compact size, opening ends at the panel's natural width. | User request: the in-dialog accordion "was not working" (cause not diagnosed) and made the dialog taller; a panel beside the settings keeps both visible. Replaces the accordion that grew the dialog downwards. |
| SD-5 | The side panel lists every shortcut in one column, grouped under two headings (Viewer: pause, previous/next, speed, full screen, close, show controls; Photo: rotate, zoom, move, normal view), each row with the action on the left and its keycaps on the right, in English and Spanish. The headings carry the same colour dots as the Help categories and the keycaps are dark with padding. | User choice of alternative A (side panel). One column reads faster than the old three-column sheet. |
| SD-6 | The panel opens to the right of the settings, which stay where they are; if that would leave the screen, the dialog is shifted left only as far as needed to stay fully on screen, and returns to its original position when the panel closes. | A window that grows off-screen hides the panel the user just asked for. |
| SD-7 | The panel has its own close button (accessible name "Close panel" / "Cerrar panel") that does the same as the row, and Esc still closes the dialog, not only the panel. | A panel that can only be closed from the row it covers feels trapped; Esc keeps its existing meaning. |
| SD-3 | The toggle works from the keyboard (focusable, Space toggles) and has an accessible name. | Same reach as the rest of the dialog. |
| SD-4 | The settings dialog opened during playback has no "Changes apply to the next slide" note. | User request: the note was unnecessary and added height. |
| SE-1 | A slide's fade in and out applies only while the slideshow is playing. Whenever it is not playing (paused, or finished), the photo on screen is drawn fully visible. A slide that is not playing and sits at its very start or very end (just navigated to, or the show finished) is drawn at its neutral framing, fitted and centred; one paused part-way keeps its motion position. | User report: with Repeat off the show ended on a black screen that stayed black even going backwards. Every motion has opacity 0 at progress 0 and 1, so a slide frozen at either end was invisible; and sweep motions also start and end with the photo (almost) off screen, so full opacity alone still left a black screen (found by a test that failed for some random effects). |
| SE-2 | With Repeat off, when the last photo's time runs out the show stops on that photo, visible at its final position, and Previous / ← shows the earlier photo (visible, paused). | Same report: the end of the show must leave the last photo to look at, and going back must work. |
| SE-3 | While playing, the fade in and out is unchanged (opacity 0 at the very start of a slide). | The fix must not remove the transition between photos. |
| SG-1 | The slideshow's drawing surface always ends on a whole device pixel inside the window: when the window's logical size times the device pixel ratio is fractional, the surface leaves the last logical pixel(s) on the right / bottom to the window's black background, so no screen column or row is half covered by it. | User report: while photos change, a thin strip of an earlier photo stays frozen at the far right edge in fullscreen. Measured at 3840×2160 @150%: the FS-7 border makes the client 3838 px wide = 2559 logical = 3838.5 device px, and the last physical column kept a stale earlier frame. |
| SG-2 | (2026-11-26) On Windows the slideshow's frames are paced by the desktop compositor: a background thread waits for each composition (`DwmFlush`, once per screen refresh) and only then does the slideshow advance its motion clock and request a paint, so each refresh gets exactly one new frame. While this pacer runs, the 16 ms timers request no paints of their own, each tick paints at once (not deferred), and the slideshow window's OpenGL swap does not wait for vsync (swap interval 0, set only for windows created while the slideshow is open; the app's previous default format is restored when it closes, so the classifier is unaffected). Where it is unavailable (other platforms, the offscreen test platform, or DWM reporting an error) the timers drive the frames as before. The pacer stops when the slideshow closes. | User report: Shift+arrows "still stutters, specially up and down". Captured what the screen showed (Desktop Duplication, every refresh): the app painted even 14.4 px steps, yet the screen showed a refresh with no movement then a 28–29 px jump about 7 times per second, because the timer-driven frames drifted against the 60 Hz composition (two frames in one refresh, none in the next). |

## Evidence (2026-11-09, real GL window, fullscreen, 2560×1440 @150%)

With playback paused and the bar visible, each `mouse-move` produced `PlayerWindow:Paint` 1,
`SlideSurface:Paint` 1, `QFrame:Paint` 2, `QPushButton:Paint` 5–6, `QLabel:Paint` 1: the whole control
cluster plus the window background. Isolating the operations inside `reveal_controls()`:
`controls.raise_()` and `_update_fullscreen_control()` each triggered the full cluster repaint
(`_update_fullscreen_control()` twice over); `_position_controls()`, `_set_idle_cursor()`,
`close.raise_()` and `hide_timer.start()` alone triggered none.
Diagnosis state: **direct causal evidence** (operation-level isolation). Windowed mode behaves the same;
fullscreen makes each repaint more visible. While playing, the GL canvas already repaints at ~60 fps, so
these extra repaints are pure overhead on top of it.

### Full control sweep (after the fix, real GL fullscreen window, widget paints / GL paints per action)

| Action | Widget paints | GL paints | Notes |
|---|---|---|---|
| Mouse move, bar visible (was 12) | 0 | 0 | SC-1 |
| Hover a bar button (was 12) | 5 | 0 | button highlight over a translucent bar needs its parents repainted |
| Previous / Next / Play / Pause click | 12 | 1 (30 while playing) | one repaint of the bar for the state change |
| Space (pause or resume) | 25 | 32 | two bar repaints: reveal plus play/pause icon and tooltip; **open item** |
| Up / Down (speed toast) | 13 | 1 | toast only |
| Fullscreen button / F11, either way | 19-22 | 1 | 2-3 resizes, 2 `Expose`; **open item**, same family as SPEC-001 FS-1/FS-2 |
| Settings dialog open | 67 (dialog's own first paint) | 1 | one `Expose`, player not repainted beyond that |
| Dialog: slider, switch, mode tile | 3-5 | 0 | confined to the dialog, nothing in the player repaints |
| Dialog Apply with window-mode change | 13 | 2 | 3 resizes, 4 `Expose`; **open item** |

### SX-3 correction (2026-11-09)

User saw the old photo for ~500 ms after closing. Real-app timeline: frame handed over and cache hit at 11 ms, classifier switched at 12 ms, slideshow hid at 22 ms, but the classifier's GL view first painted at 48 ms: Windows showed the window's last presented frame (the old photo) until then. Fix: the classifier repaints synchronously before the slideshow hides. After: paint at 30 ms, hide at 84 ms. The test now requires a paint of the new photo before the hide, not just loading it.

### Wheel zoom performance (2026-11-09, real GL fullscreen 2560x1440 @150%, 6000x4000 photos)

Frame intervals while playing: 1x median 16.7 ms / p95 16.8 / max 20.5; while zooming 16.7 / 16.8 / 17.7; held at 5x 16.7 / 16.8 / 17.1. No measurable cost: the zoom only changes the rectangle the motion already draws.

### Black screen at the end of the show (2026-11-10)

User report: Repeat off, the slideshow ends on black and stays black, also after going back. Measured `MotionEffect.evaluate(...).opacity` at progress 0 / 0.05 / 0.5 / 0.95 / 1: 0.0 / 0.42 / 1.0 / 0.42 / 0.0. Code path: `controller.next()` at the end sets `_elapsed = duration` (progress 1) and `playing = False`; `previous()` → `_navigate()` restarts the slide at progress 0 paused. `paint_slide` always applied the motion's opacity, so both frozen states drew an invisible photo.
Diagnosis state: **direct causal evidence** for the mechanism (measured opacity, code path); the report itself was not reproduced in the GUI. The new test shows the old code paints black.

### Frozen strip at the right edge (2026-11-10, real GL fullscreen, 3840×2160 @150%)

Probe: real `PlayerWindow`, fullscreen, six solid-colour photos at 3 s, the screen grabbed every 120 ms and the rightmost columns compared with the centre. Geometry: window rect 0,0–3840,2160, client 1,1–3839,2159 (the FS-7 border), Qt window 2559×1439 logical, canvas 3838.5×2158.5 device px. Column x=3838 (the last client column) showed a previous photo at full brightness (e.g. red while the green photo played, or while the centre was black mid-fade) in 144 of 232 samples; its neighbours were correct and the border column x=3839 stayed black. Bottom rows were not affected.
Candidate fixes, same probe (16 s each): unchanged 61/128 isolated-strip samples (44 with the edge colour different from the photo); surface ending on a whole pixel (2558 logical = 3837 device) **0/128 (0)**; repainting the whole window every frame 77/127 (42), so a missed repaint is ruled out. Diagnosis state: **direct causal evidence** for the condition (fractional device width of the GL surface) and the cure; *why* Qt's composition leaves that column stale was not traced into Qt.

## Evidence (2026-11-25, pan stutter, real GL fullscreen 3840×2160 @60 Hz)

Probe: real `PlayerWindow`, striped 4000×2667 photos, motion strength 100, Shift+→ held via `keybd_event` (Windows auto-repeat arrives as KeyRelease+KeyPress pairs with `isAutoRepeat()` and Shift set, so key handling was correct). Paints every 16.66 ms, but per-frame pan steps varied 5.8–7.9 px (ideal constant ~6.6) and at 816 ms one frame repeated (0 px) followed by a 13.35 px step. Cause: `_pan_tick` ran on its own 16 ms `QTimer` and set the position; paints happen at vsync, so the two clocks beat. Diagnosis state: **direct evidence** for the uneven steps and their mechanism; the fix (SP-6) was proven offscreen only, the feel is not yet verified in the GL window (no further visible probes run at the user's request).

## Evidence (2026-11-26, real GL fullscreen 3840×2160 @150%, 60 Hz, real keys via keybd_event)

After the first SP-6 version (positions computed at paint time from the measured interval), holding Shift+↓ / Shift+→ for 0.8 s, 6 runs alternating: paint interval median 16.67 ms, sd 0.34–1.59 ms, min 9.2 ms, max 24.4 ms, no drops > 25 ms; step variation (sd/mean) 1.7–10 % (down: 9.54 px mean, 5.17–14.31 px in the worst run). Both directions are affected alike; vertical steps are smaller (0.4 × height per second), which may make the wobble easier to see. Diagnosis state: **direct evidence** that the per-frame step followed the paint-time jitter while the display interval is fixed; that this jitter is what the user sees is inferred (consistent with the report, not proven).

## Evidence (2026-11-26, what the screen showed, 3840×2160 @60 Hz)

Probe: real GL fullscreen slideshow (strength 0, barcode-pattern photo), Shift+↓ held with real keys; a separate process captured the screen with Desktop Duplication (`dxcam`, full frame, a new image on every composed refresh, no gaps > 25 ms) and measured the photo's displayed vertical shift per refresh by profile correlation. With SP-6 already giving identical 14.36 px steps per paint, 80 refreshes during the hold showed `+14` per refresh except 10 pairs of `+0` followed by `+28/+29`. Diagnosis state: **direct evidence** of the displayed hitch and of its period (paints at the timer's 16 ms beat vs the 16.67 ms refresh).

With the pacer alone the hitches dropped but remained in some runs (6, 5, 11, 0 still-then-double refreshes in 4 runs, 295 refreshes): timestamps taken when `DwmFlush` returned showed each paint ending ~15.6 ms later, i.e. the GUI thread was blocked in the OpenGL swap (vsync wait, swap interval 1) and handed its frame to DWM right at the next composition. Same probe with swap interval 0 + pacer: **0 hitches in 4 runs (298 refreshes)**, both directions.

## Decision log

- 2026-11-26 — SG-2: swap interval 0 scoped to the slideshow's lifetime (default format swapped in on open, restored on close) rather than app-wide: the classifier's GL view and its fullscreen rules (SPEC-001) were not part of the measurement. No tearing expected: the window is composed by DWM (the FS-7 border keeps it from exclusive/independent flip).
- 2026-11-26 — SG-2: pace frames from DWM composition (`DwmFlush` in a thread) rather than a timer, an OpenGL swap interval (the QOpenGLWidget is composed into a borderless window by DWM, so the swap did not hold the app to the refresh, as measured) or `frameSwapped` (would follow the same unsynchronised swaps). The motion clock advances on the same beat so the Ken Burns movement also gets one step per refresh.

- 2026-11-26 — SP-6 revised: whole-refresh steps with a real-time accumulator, instead of the raw paint interval. Alternative (vsync timestamps from the swap chain) is not exposed by Qt for QOpenGLWidget or the raster fallback.

- 2026-11-25 — SP-6: view glide advanced inside the paint from the frame's own time instead of on a timer, so a frame can never repeat or double a step. Chosen over syncing the timer to vsync (Qt gives no portable vsync callback for the raster fallback).

- 2026-11-25 — Keyboard pan softened the same day (SP-1): ease 0.07 → 0.16 s, hold 0.5 → 0.4 window/s, tap still 5%. Drag keeps the quick follow so the photo stays under the pointer; wheel and Backspace keep it too (not reported).
- 2026-11-25 — Keyboard zoom softened (SZ-9): tap ×1.1 with a slower glide, hold = continuous ×1.8/s instead of one ×1.25 per auto-repeat. The wheel kept ×1.25 and its quicker ease: it was not reported and one notch is a deliberate gesture. Pan and zoom share the slower ease while a key zoom runs, so the centre of the screen stays fixed during the glide. Feel not verified in the real app: needs the user's eyes.

- 2026-11-10 — Keyboard zoom moved from Shift+↑/↓ to Ctrl+↑/↓ the same day (SP-1, SP-5, SZ-7), after discussing with the user: Shift+arrows = move in both views, Ctrl+↑/↓ = zoom in both views, all reachable with the right hand.

- 2026-11-10 — Frozen right-edge strip: inset the surface to a whole device pixel (SG-1) instead of dropping the FS-7 border (which would bring back the fullscreen black wall) or repainting more (measured useless). The one uncovered device column is the window's black background, next to the black FS-8 border.

- 2026-11-10 — Minimum zoom 1× → 0.5× (SZ-8). Chosen: down to 0.5× (three full ×1.25 steps, then the limit) rather than exactly two, so there is a visible margin beyond the two steps asked for, and the photo stays big enough to recognise. Only the slideshow: the classifier has its own zoom limits and was not asked about.

- 2026-11-10 — Shift+↑/↓ moved from panning to zooming (SP-5, SZ-7) at the user's request. Cost: the only keyboard way to pan vertically is Ctrl+↑/↓ (and mouse drag). Existing users who pan with Shift+↑/↓ will notice.

- 2026-11-10 — First version of SE-1 only removed the fade; the SE-2 test then failed for about 1 run in 4 (random effect: for the sweep motions the photo is off screen at progress 0 and 1, e.g. `v2-07` ends 699 px right). Neutral framing at the two ends fixed that; the test now forces a sweep effect so it fails every time without the rule.
- 2026-11-10 — Fade only while playing (SE-1). Alternatives: hold the last frame only at the end (leaves paused-then-Previous black), or start paused slides at a mid-motion progress (changes the clock, the pan and the history tests). Cost accepted: pausing during a fade makes the photo jump to full brightness.

- 2026-11-09 — Exit lands on the photo being watched (SX-1). The previous verification note "Escape back to the unchanged classifier selection" is superseded by user request; the classifier state is still untouched when the slideshow ends on its starting photo (SX-2).

- 2026-11-09 — Fast path in `reveal_controls()` instead of throttling mouse moves: with nothing to change,
  doing nothing is cheaper and has no timing side effects.

- 2026-11-09 — Shortcuts moved from an accordion to a side panel (SD-2, SD-5..SD-7). Three alternatives were mocked (side panel, popover on the button, inner view with back arrow); the user chose the side panel. Not verified in the real app yet: the offscreen test screen is 800x600, so the on-screen clamp (SD-6) is proven there but the look and the animation feel need the user's eyes.

## Open items

- Space/pause repaints the bar twice; the mode change (button, F11, Apply) resizes 2-3 times. Specify and test before changing.
