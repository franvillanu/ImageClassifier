# SPEC-008 — Rotate and align (advanced rotation)

Status: active, started · Code: `editor/align.py` (geometry), `editor/align_screen.py` (screen),
`app.py` (`rotate_action`, `open_align`, setting), reuses `imaging/huge.edit_file` and `ui/huge_job.py`
Tests: `tests/test_spec_rotate_and_align.py`

By default R and the rotate button turn the photo 90° (unchanged). With the setting **Advanced rotation** on, they open
a small screen to rotate by any angle and straighten, **without cropping**: the canvas grows to hold the whole photo and
the empty corners are black. It works for every photo size; on maps it is the way to straighten without the crop box.
(Cropping and straightening with trimmed corners stays in Edit; see SPEC-007 for huge images.)

## Requirements

| ID | Requirement | Why |
|---|---|---|
| RA-1 | Settings > Viewing has "Advanced rotation", off by default, saved in the config (`advanced_rotation`). With it off, R and the rotate button behave exactly as before. | User: by default the rotation is just the 90° angles; the advanced one is optional. |
| RA-2 | With it on, R and the rotate button open the rotate-and-align screen, except while "Rotate applies to all images" is on (that keeps the immediate 90° turn). | That option rotates the whole folder at once; a per-photo screen does not fit it. |
| RA-3 | The screen shows the whole photo rotated by the chosen angle on a black canvas that is as large as the result: width = W·\|cos a\| + H·\|sin a\|, height = W·\|sin a\| + H·\|cos a\|. It offers the straighten ruler (-45° to 45°, 0.1° steps), turn 90° left/right, auto-straighten, the size of the result, and Save (copy or replace) and Cancel (Esc). Cancel changes nothing. | User: rotate and align in one screen, like the crop screen but without cropping. |
| RA-4 | Save renders the result from the file, whatever its size: EXIF upright, 90° turns, the angle, in one resampling; nothing is cropped (the whole photo is inside the result), corners are black (transparent only when the file already has alpha). The output has exactly the canvas size of RA-3. A progress dialog shows a real percentage and can cancel; cancel or failure leaves the original untouched. | The same job as SPEC-007 HI-10, so a 900 MP map and a phone photo take one path. |
| RA-5 | Save is not offered when nothing changed (angle 0 and no 90° turns). | Avoid rewriting a photo for nothing. |
| RA-6 | The screen does not open while the photo has unsaved changes in the viewer (rotation by R is not one; sharpen/crop/brightness are): it says to save or undo them first. | The save works on the file, so it would silently drop them. |
| RA-7 | The screen zooms and pans so the user can check where the photo is being aligned: the wheel and + / - zoom about the pointer (or the centre), from fitted up to 4 screen pixels per pixel of the frame it shows (400 % for a normal photo; when the frame is a reduced copy, as for a huge map, never beyond 100 % of the real pixels). The level is shown relative to the real pixels, as "Fit (5 %)" when fitted and "Zoom 100 %" otherwise; dragging pans while zoomed; double-click, Backspace or Ctrl+0 fit again. The zoom level is shown next to the result size. The frame can never leave the view, and zoom/pan never change the result. A fine grid at a fixed screen spacing shows while the ruler is dragged. | User: some images need the user to see where they are rotating. A grid in screen pixels stays useful at any zoom. |
| RA-8 | Zoom, pan, turns and angle changes never copy or rebuild the photo frame: the screen draws the one frame it was given (long side up to 8192 px, so zoom shows real detail) and Qt only touches the pixels inside the view. While the ruler or a pan drag is active the photo is drawn with fast sampling and smooth again on release. | User: no performance sacrifice. A per-turn rotated copy of an 8192 px frame is 235 MB. |
| RA-9 | In the rotate-and-align screen, pressing R turns the preview 90° clockwise, just like the right-turn button, and keeps the chosen straighten angle. R also works after dismissing the replace confirmation. | User: keep the basic rotation shortcut available inside advanced rotation. |

## Evidence

- 2026-11-21: the file render of the expanded frame (reusing `huge.edit_file`) on a 640 x 400 image at 20, -12.5 and 44 degrees:
  output equals the formula size, both corner markers fully inside (red/blue pixel counts within 20% of the original
  1600), corner pixels < 12 (black), centre unchanged; quarter turns alone are bit-exact (`np.rot90`). `py -m pytest -q`: 516 passed.
- 2026-11-21 (zoom): painting a 8192 x 5461 frame tilted 3.7 degrees into the screen's view (offscreen raster, grab checked to
  contain the photo): 4.8 ms fitted, 1.3 ms fully zoomed. Turns/zoom/pan/angle keep the same `QImage` (cache key unchanged).
- 2026-12-05 (RA-9): the shortcut test failed before the handler was added (the preview stayed at 0°). In the running Windows
  app, R opened the screen from the viewer and turned the preview with the ruler focused. In both windowed and fullscreen
  modes, R and the clockwise button each caused one canvas paint wave and zero top-level expose or resize events.
  A second test reproduced the viewer shortcut taking over after the replace confirmation was dismissed. It passed
  with native Windows Qt after restoring focus and disabling the viewer shortcuts again.

## Decision log

- 2026-11-21: a separate small screen, not a mode of the crop canvas: the crop canvas is built around keeping its frame
  inside the photo (`fit_to_angle`, `clamp_center`), so letting it grow past the photo would change its core rules.
- 2026-11-21: user chose black corners (not transparent, not trimmed) and "setting makes R open the screen".
- 2026-11-21: the zoom limit follows the frame's own detail (4 screen px per frame px), not the real pixel count: past that
  a map would only get blurrier, and a true 1:1 view of a 32,000 px map needs a tiled viewer (not built).
- Unverified offscreen: how the screen looks and feels.
- 2026-12-05: inside the screen, R uses the same turn action as the clockwise button, preserving the straighten angle.
