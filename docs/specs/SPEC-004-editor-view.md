# SPEC-004 — Editor view (compare with the original, zoom and pan)

Status: active, started · Code: `editor/editor_window.py` (`_set_compare`, `_build_tabs`, `_layout_overlays`), `editor/adjust_canvas.py`, `editor/crop_canvas.py`,
`editor/geometry.py` (`oriented_to_source`, `output_to_source`)
Tests: `tests/test_spec_editor_view.py`

## Requirements

| ID | Requirement | Why |
|---|---|---|
| ED-1 | While the compare button (or `\`) is held, the original is drawn at the same screen scale as the edit, and the source point shown at the centre of the edit's view stays at that same screen point. This holds on the Ajuste tab when zoomed and panned, with a crop, a straighten angle or a 90° turn / flip (the original is shown unturned), and on the Crop tab. Released, the edit comes back where it was. | User report (2026-11-10): comparing a zoomed, panned photo showed the original re-centred, so a different part of the photo appeared and the comparison was useless. Cause: the compare paint forced the view centre to (0.5, 0.5). |
| ED-2 | Clicking or dragging on the Ajuste canvas keeps its background colour and the space kept free for the floating controls. | Stray lines in `mouseReleaseEvent` reset the background to black and the insets to zero on every mouse release, so the photo jumped after the first pan and the background colour was lost. |
| ED-3 | The Recortar and Ajuste modes are labelled tabs (icon + name) at the start of the bottom tool row; the active one carries the accent bar. There is no vertical icon rail on the left edge, and the top of the window only holds the close button. | User (2026-11-10): the left rail and the top-right buttons were far from the toolbar and the photo, so the eye kept jumping between corners. Layout "A" (one dock) is being tried against "C" (tabs top-left): everything the hand uses is in one row. |
| ED-4 | Deshacer, Rehacer, Restablecer and Comparar are in the bottom tool row on every tab (Recortar, Ajuste and the result after Listo), after the current tab's tools. | They are the most frequently used actions, so they sit next to the slider and the tools the hand is already on, not in the far-left rail. |
| ED-5 | The bottom row ends in exactly one accent button: Listo while cropping, Guardar on the other tabs (Guardar is hidden while cropping). Guardar's options open above it when there is no room below. | One finishing button in one fixed spot: it is always clear which button ends the current step, and Guardar sits with the other tools instead of in the far corner. |
| ED-7 | The bottom row fits inside windows down to 1280 px wide on every tab: when it would not fit, the Recortar/Ajuste tabs first drop their labels (the name stays in the tooltip), then the straighten ruler narrows (not below 200 px). In wider windows the labels and the full ruler come back. | With the tabs and Guardar in it (ED-3, ED-5) the row is about 1510 px when cropping and 1420 px on Ajuste, wider than 1280–1366 px laptop screens, so its ends would be cut off. |
| ED-8 | The bottom row sits on a near-opaque rounded grey dock, with thin dividers between its groups, and the selected adjustment is shown as a filled blue-grey rounded square. A zoomed photo under the dock never shows through it. | User (2026-11-10, screenshot): the row floated transparently over the photo, so after zooming in the icons and labels got lost in the picture; the design mock-up had a smooth rounded grey container. |
| ED-9 | The automatic-adjustment button (Ajuste automático) shows the magic wand, and the automatic straighten button shows its own straighten icon (a tilted frame over a level line), different from the wand and from the sparkles. | User (2026-11-11): the wand was on auto-straighten, where it says nothing about straightening, while auto-adjust (the real "magic" action) had plain sparkles. |
| ED-10 | The straighten ruler draws one tick every 5° (19 ticks from −45° to 45°); the labelled ticks (every 15°) are longer and the 0° tick is the longest. There are no 1° ticks. | User (2026-11-11, screenshot): with a tick every degree (91 lines) plus labels, the crop bar's ruler looked like a barcode and hurt the eye. Fine angles are still set by dragging, the arrow keys (0.1°) and the readout. |
| ED-11 | The dial that sets the selected adjustment (Nitidez, Brillo…) sits on the same near-opaque rounded grey container as the bottom row, directly above it, so its label, ticks and value are readable over any photo; the photo keeps the space above the dial's container. | User (2026-11-14, screenshot): the dial floated bare over a light, textured pavement and its ticks and "Nitidez +30" got lost; ED-8 had only given the bottom row a container. |
| ED-12 | The viewer's floating menu has one Editar button (sliders icon) that opens the editor on the Ajuste tab, in place of the separate Brillo and Nitidez buttons (both opened the same tab); Recortar stays. | User (2026-11-14): "Brillo y nitidez lo reemplazaría por un único icono de editar"; two buttons for one destination only added clutter. |
| ED-6 | Without the rail, the space kept free on the photo's left and right is the same and only the edge gap, so the photo is centred and can use the full width. | The rail's width was reserved on both sides, shrinking wide photos for no reason. |
| ED-13 | While resizing in Recortar, each dragged edge within 8 canvas pixels of the corresponding horizontal or vertical axis through the photo's centre snaps to that axis. Free corners can snap on both axes at once. The threshold stays constant with zoom and the axes follow the photo with pan and straightening. Once snapped, the edge stays on the axis until the pointer is more than 14 canvas pixels away (hysteresis), so a pointer resting near the 8 pixel boundary cannot toggle the snap and the guide back and forth. Dragging farther away resumes free resizing, and releasing on the axis keeps the snapped crop. | The user needs to find and crop precisely at the halfway point of a photo. |
| ED-14 | Each active midpoint snap shows a blue guide through the photo's centre, clipped to the photo. The guide disappears as soon as the edge leaves the snap range or the drag ends. | The guide shows which halfway point the edge has reached. |
| ED-15 | Midpoint snapping respects the image bounds, minimum crop size and locked aspect ratio. If the ratio only allows one of two nearby axes, the closest reachable axis wins. | The crop remains valid and keeps the selected proportions. |
| ED-16 | The dark veil outside the crop frame never covers the inside of the frame, on any repaint, including when a frame edge lies on a photo edge up to floating-point rounding (a crop anchored at the photo's corner). | `QPainterPath.subtracted()` returned a path that still covered the frame for edges differing by ~1e-12, so the crop interior flickered dark/bright while dragging. |

## Evidence

- 2026-11-10 — `AdjustCanvas.paintEvent` used `center = (0.5, 0.5)` whenever a compare image was set, ignoring
  `_center`; `set_compare` only received the zoom. Screenshots from the user: edit zoomed on the lower half,
  compare showed the top (title) half at the same scale.
- 2026-11-10 — `AdjustCanvas.mouseReleaseEvent` contained a pasted copy of `__init__`/`set_insets` lines that
  set `_bg` to black and `_insets` to `(0, 0, 0, 0)`.
- 2026-11-10 — Proof of the fix: with only the old centring (and the old release reset) put back, the three
  compare tests and the ED-2 test fail; with the fix, all 8 tests in `test_spec_editor_view.py` pass.
- Real-app check: not run by the agent (GUI); the user verifies by relaunching from the branch.
- 2026-11-10 — ED-3..ED-6: the old layout put the modes and undo/redo/reset in a vertical rail at the far left
  (screenshot from the user) and reserved that rail's width (76 px) on both sides of the photo. Six layouts were
  mocked up on a Claude Design canvas; the user chose "C". Proof: the six new tests fail on the old layout
  (`rail` exists, history not in the bottom row, Guardar is Primary while cropping, insets 76/76) and pass
  with the change. Full suite: only `test_sx2_closing_on_the_starting_photo_leaves_the_classifier_untouched`
  fails, and it fails the same way on unmodified `main` in a full run (passes alone): unrelated.
- Real-app check of ED-3..ED-6: not run by the agent (GUI); the user verifies by relaunching from the branch.
- 2026-11-10 — Branch `feature/editor-toolbar-layout-a` (trial of layout A): ED-3 and ED-5 rewritten for the
  single dock (tabs and Guardar move into the bottom row) and ED-4 no longer requires undo/redo to start the row.
  The changed tests fail on layout C (tabs at the top, Guardar in the top-right) and pass with A.
- 2026-11-10 — ED-7 measurement (offscreen, Spanish labels): row width crop/Ajuste/result = 1509/1423/707 px
  at full size. Fitted: 1366 px window → crop 1293 (ruler 360, icon tabs), Ajuste 1207 (icon tabs);
  1280 px → crop 1248 (ruler 315), Ajuste 1207. Below about 1240 px the Ajuste row still overflows. The three
  ED-7 tests fail on layout C's code (no compact tabs) and pass with the fit.
- 2026-11-10 — ED-8: screenshot of the transparent row over a zoomed, light photo. Proof: rendering the editor
  over an all-white photo zoomed 4×, a pixel inside the row's margin is #ffffff (old: the photo shows through)
  and #232326 (new); the selected adjustment's corner pixel is #efefef (old, photo) and #263449 (new). The ED-8
  test also fails on the old code (no `Divider`).
- 2026-11-11 — ED-9: `btn_auto` (auto-straighten) used glyph `auto` (the wand) and `btn_enhance` used
  `enhance` (sparkles). The ED-9 test fails on that code and passes with the swap.
- 2026-11-11 — ED-10: `StraightenRuler` had MINOR=1, MAJOR=5, so 91 ticks in about 360 px (one every 4 px).
  The ED-10 test fails on that code (91 ticks) and passes with 19.

- 2026-11-14 — ED-11: the `ValueDial` was a bare widget over the photo (screenshot). The ED-11 test fails on that layout (no container behind the dial) and passes with the container.
- 2026-12-06 — ED-13–ED-15: the drag tests reproduce off-centre crops and missing guides on the old canvas.
  In the native Windows viewer, a corner drag on a 1600 × 1000 photo ended at 808 × 508 windowed
  and 804 × 504 fullscreen after zooming and panning. With snapping, both ended at 800 × 500 and
  applying the crop kept that size. Native window captures showed both guides during the snap, and
  neither after moving away or releasing. Each drag (press, four moves, release) produced six canvas
  paint waves and zero top-level Expose or Resize events before and after the change in both modes.

- 2026-12-06 — ED-13 flicker report (user, real app). Offscreen drag in 1 px steps showed the edge jumps
  8.5 px → 0 → 8.5 px at the single 8 px boundary: no feedback loop, no view change, but a pointer resting at
  the boundary toggles snap and guide on every pixel of tremor. Hypothesis (not reproduced live): that toggling
  is the flicker. The hysteresis test fails on the old code (edge follows the pointer at 9 px after engaging).

- 2026-12-06 — ED-16 (user GIF, 61→36 frames at 5 fps): while dragging the bottom edge up with the crop anchored at the photo's top-left, the interior alternates between true colour and the veil's dim grey from one frame to the next (pixel at the frame centre (70,26,14) vs (32,8,2); outside unchanged). The veil was `image.subtracted(frame_path)`. Isolated Qt test: with frame and photo edges equal, 0/5000 failures; differing by 1e-12, 182/5000; by 1e-9, 1206/5000; by 1e-7 or more, 0. The snap code produces exact halves with ~1e-13 noise on the anchored edges, which is why it appeared with the guides. Fix: fill an odd-even path (photo polygon + frame rectangle) instead of a boolean subtraction. The ED-16 test renders 300 such frames: it fails on the old subtraction (interior dark) and passes with the odd-even path (0 of 300). Why the snap made it start (exact halves leaving ~1e-13 noise) is a hypothesis; the Qt behaviour and the GIF are measured.

## Decision log

- 2026-11-10 — Spec started. The anchor for compare is the view centre (not the cursor): it is defined on both
  tabs and does not depend on where the button is. With a straighten angle the original is drawn upright, so
  only the centre point lines up, not the whole frame.
- 2026-11-10 — Layout C over A (one dock): the mode tabs stay put while the bottom row changes with the mode,
  and Guardar stays where Windows users expect it. A's single primary slot was its advantage, so ED-5 takes it
  over: Guardar goes plain while cropping. Reset sits after Compare at the end of the row, not with undo/redo,
  so a destructive action is not next to the most-clicked buttons.
- 2026-11-10 — The user asked to try layout A too, on its own branch, to compare both in the real app. Only one
  of the two branches will be merged; the spec on that branch is the one that stands.
- 2026-12-06 — With straightening applied, the snap axes run parallel to the crop frame and pass through
  the centre of the photo. The guide spans the visible photo to make the midpoint visible beyond the frame.
