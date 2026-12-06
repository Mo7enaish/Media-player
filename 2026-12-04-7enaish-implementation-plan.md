# Implementation Plan — 7enaish Media Player V1

## Context
This plan follows three sources:
- `D:\Henaish\Media player\2026-12-04-media-player-design.md` (updated) for behaviour
- `2026-12-04-7enaish-ui-spec.md` (new, approved) for all look and show/hide behaviour
- `design/mockups/*.html` for exact values only; where a mockup and the UI spec disagree, the UI spec wins

The goal is a personal Windows player built with Python, PySide6 and libmpv (`python-mpv`). The controls are transparent and drawn over the video, so **Qt owns the video surface**: mpv draws into it through its render API (OpenGL), not by embedding a window.

Environment: Python 3.11.9 is installed. **ffmpeg 9.0.2 full build** is on PATH. PySide6, python-mpv, pytest and PyInstaller are not installed. `libmpv-2.dll` and the fonts and icons are not set up yet.

Naming:
- App name **7enaish Player** (by Henaish, renamed 2026-12-06); package `hplayer`
- Executable `7enaishPlayer.exe`; data in `%APPDATA%\7enaish\`
- Window title `<file name> — 7enaish Player` while playing, `7enaish Player` on the start screen

## What the design files fix (read again 2026-12-04: UI spec incl. §4.1 and §6.1, all 8 mockups)
**Your decisions (now in the UI spec):**
- Header menus look like the §4 menus and open below their button (§4.1).
- "Can't play this file: <name>" is a toast on the start screen (§6.1).
- "File not found" is a dialog in the resume-prompt style, with Cancel / Remove from list (§6.1).
- Icons are the mockup SVGs as they are, plus Lucide `volume-x` and `minimize` at a 1.8 px stroke.
- The "7" in the logo is `accent`.

**Header menus (§4.1, `header-menu.html`):**
- Popup: 240 px wide (Recent files 300 px), `surface`, 1 px `border`, radius 14, padding 6, the §4 shadow. It opens 4 px below the button (top 46 px), left-aligned.
- While a menu is open, its header button gets a `surface-2` background and `text` color.
- Items: 32 px, padding 0 12, radius 8, 13 px, gap 16. The shortcut sits on the right in 12 px `muted`. Hover = `surface-2`.
- A submenu shows a 14 px chevron (`m9 6 6 6-6 6`, stroke 2) and opens to the right with a 4 px gap.
- Separator: 1 px `border`, margin 4/6. Disabled items: 45 % opacity. A checkable item has a 16 px check slot on the left.
- **File:**
  - Open… `Ctrl+O`
  - Recent files ›
    - header "RECENT FILES"
    - up to 10 names
    - ─
    - Clear list
  - ─
  - Exit `Alt+F4`
- **Playback** (all items disabled with no file open):
  - Play/Pause `Space` · Stop
  - ─
  - Faster `]` · Slower `[` · Normal speed `Backspace`
  - ─
  - Next frame `.` · Previous frame `,`
  - ─
  - Fullscreen `F` · Show info `I`
  - ─
  - Reopen with software decoding
- **Settings:** Force software decoding (checkable; stored in app settings, applies to the next file opened).
- Where spec and mockup differ, the spec wins: the submenu is top-aligned **with its item**, while the mockup aligns it with the menu top.
- Built as one custom `PopupMenu` class (`ui/menus.py`) with these variants: speed, track, header and submenu. It is not a styled `QMenu`, so the radius, shadow and opacity match.

**Error toast (§6.1, `error-toast.html`):**
- Position: bottom-center of the start screen, 28 px from the bottom.
- Box: 44 px tall, padding 0 18 0 14, radius 22, `surface`, 1 px `border`, shadow `0 12px 32px rgba(0,0,0,0.45)`, gap 10.
- Content: an 18 px warning triangle (stroke 2, `warn`) and 13 px text in `text`, with the file name in 600.
- Behaviour: 4 s, then a 200 ms fade. A click dismisses it, and a new toast replaces the current one.

**File-not-found dialog (§6.1, `file-not-found.html`):**
- The same card as the resume prompt (`ResumePrompt` and this dialog share a `ModalCard` base).
- Title row: 18 px `warn` triangle + "File not found", 19 px 600, gap 10.
- Body: `"<name>" was moved, renamed or deleted.` in 13 px `muted`, line-height 1.5.
- Buttons: Cancel (`surface-2`, "Esc") and Remove from list (`accent`, default, "Enter").
- It opens when a card or Recent row is clicked and the file is gone. Remove from list deletes the entry from the store.
- On the player screen, notices stay on the mpv OSD.

**Mockup renders:**
- **Mockups open in a browser** (UI spec §0). I render each one to a 1280×800 PNG with headless Edge/Chrome (`--headless --screenshot --window-size=1280,848`), in `design/renders/`. Phases 4a/4b and 5 compare `QWidget.grab()` screenshots of the app at 1280×800 against these PNGs.
- **Icons come from the mockups' inline SVGs, copied exactly** into `assets/icons/*.svg`, with their own stroke widths:
  - stroke 1.6: back-30/fwd-30 arrows, upload
  - stroke 1.8: volume, captions, settings gear, fullscreen, audio-waveform, file-video
  - stroke 2: plus, x
  - stroke 2.2: check
  - stroke 2: warning triangle, chevron
  - filled: pause (two rounded rects), play
  The "30" is drawn as text (9 px 600, top 17 px) inside the 44×44 button, not part of the SVG. Only **`volume-x` and `minimize`** are missing from the mockups. They come from Lucide (ISC) at 1.8 stroke, so there is no full Lucide download.
- **Values the mockups add** (the spec doesn't give them; the spec wins wherever both give one):
  - `theme.py` holds the §2 tokens plus these named extras:
    - `recent-heading #C9CCD8` (15 px 600)
    - `recent-row #14151E`
    - `thumb-progress-track rgba(255,255,255,0.18)`
    - `dialog-progress-track #2A2D40`
    - `hover-fill rgba(238,240,246,0.35)`
    - `btn-active-bg rgba(255,255,255,0.12)` (the CC button while its menu is open)
    - `drop-border #2C2F42`
    - `bg-outside #05060A` is not used, because it is only the browser page around the mockup
  - Header: 52 px, padding 0 24, gap 20. Nav items are pill buttons, 32 px tall, padding 0 12, radius 16, 13 px `muted`. The file name sits on the right, 13 px `muted`.
  - Menus:
    - speed menu: padding 6, header padding 8/10/6, items padding 0 10, check column 15 px, gap 8
    - track menus: padding 8, items gap 2, padding 0 12, check column 16 px, gap 10, a 1 px `border` divider (margin 6/4) above the footer, footer 11 px
    - Menu bottom sits 80 px above the video's bottom edge, right-aligned to its button
  - Timeline tooltip: 26 px tall, padding 0 10, 18 px above the track.
  - Controls: groups have a 2 px gap. Icon sizes: volume/settings/fullscreen/audio 21 px, CC 22, ±30 26, play/pause 24. The volume slider has a 10 px right margin. The speed badge is 15 px tall, at top 4 / right 1. The CC underline is at bottom 6, inset 13.
  - Resume card: gap 18 between blocks, 6 between title and subtitle. Start over 500 weight with padding 0 18; Resume 600 with padding 0 20. The hints are 11 px (`muted` / 60 % opacity).
  - Start screen: block gap 22; card gap 10, title-row gap 8, meta margin-top 3. The remove button is 32×32, radius 16, `muted`, 14 px x. The bottom section has margin-top 8. Recent rows have padding 0 14, gap 14, an 18 px icon, 13 px name, 12 px status. The drop zone has a 28 px icon, gap 8, 13 px text with **Ctrl+O** in `text`.
  - Subtitles: mpv `sub-font="Noto Naskh Arabic"`, weight 600, about 34 px at an 800 px window, black border and shadow.

**Subtitles follow the overlay:**
- While the controls are visible, subtitles sit above them (mockup: bottom 104 px over a 118 px overlay, i.e. 48 scrim + 14 timeline + 56 controls). When the overlay hides, they drop back to their normal position.
- Rule (pure function `core/sub_layout.py: sub_margin(overlay_visible, video_h_px) -> int`):
  - mpv's `sub-margin-y` is in script-resolution units of a 720-line scale, so pixels are converted with `px * 720 / video_h_px`
  - visible → the margin is the control row + timeline + a 30 px gap above the timeline (bottom ≈ 104 px at 800 px), converted
  - hidden → mpv's default 22
- The controller listens to OverlayVisibility's `changed` signal and to video resizes, and calls `engine.set_sub_margin(value)`.
- The margin changes as soon as the 200 ms fade starts, so subtitles never sit under fading controls.
- `EngineProtocol` gains `set_sub_margin(units: int)` (a stub change made by Opus in Step A).
- **Places where the spec overrides a mockup:**
  - menu radius 14 (the subtitle mockup has 16)
  - Start over and Cancel use `surface-2 #22253A` (the mockups have #24273A)
  - the Recent submenu is top-aligned with its item (the mockup aligns it with the menu top)

## Architecture
```
UI (Qt: VideoSurface + overlay widgets + start screen)
   │ calls / signals            ▲ OverlayVisibility (pure; drives show/hide + cursor)
   ▼
PlaybackController (pure Python + Qt signals; resume, hw fallback, tracks, speed)
   │ EngineProtocol
   ▼
PlayerEngine (python-mpv + MpvRenderContext)   ◀── FakeEngine in tests
```
- **PlayerEngine** wraps mpv: options, commands, properties turned into signals, and the render context. No business rules.
- **PlaybackController** holds the rules:
  - the resume flow (prompt, saving every 5 s and on pause/stop/switch/close, the <30 s and >95 % rules)
  - hardware fallback (watchdog, one software retry, then a clear error)
  - restoring tracks per file, A/J cycling, speed steps, the recent list, OSD texts
- **OverlayVisibility** has no Qt widgets. It applies every rule in UI spec §3.3 and is tested without a window.
- **VideoSurface** (`QOpenGLWidget`): mpv renders into Qt's framebuffer. The overlay widgets are ordinary Qt children drawn on top with QPainter (QOpenGLWidget composites them, so translucency works). There is no native mpv window, so keyboard and mouse go straight to Qt.

## Project layout
```
main.py                         entry; Unicode-safe command-line path; sets AA_UseDesktopOpenGL + QSurfaceFormat
hplayer/
  core/        types.py speed.py resume.py tracks.py hw_watchdog.py store.py overlay_visibility.py
  engine/      protocol.py (EngineProtocol, Opus)   player.py (PlayerEngine + render context)
  controller/  playback.py (PlaybackController)
  ui/          theme.py (UI-spec tokens only)  fonts.py  icons.py (Lucide SVG → QIcon in a given color)
               video_surface.py  overlay.py (scrim + timeline + controls row)  timeline.py
               control_bar.py  menus.py (speed/subtitle/audio popups)  resume_prompt.py
               start_screen.py  header.py  main_window.py
  assets/      fonts/ (Sora 400/500/600, Noto Naskh Arabic 600, OFL.txt)  icons/ (SVGs copied from the mockups + Lucide volume-x/minimize, LICENSE)
design/renders/                 PNGs of the mockups (reference for screenshot comparison)
tests/         fakes.py (FakeEngine, FakeClock)  test_core_*.py  test_overlay_visibility.py
               test_controller_*.py  test_engine_media.py
scripts/make_test_media.py      ffmpeg → test_media/
spikes/render_spike.py          video + one translucent button + 200 ms fade
hplayer.spec  requirements.txt  vendor/libmpv-2.dll
```

## Step A — Interface stubs (Opus writes these before any subagent starts)
I write full signatures, docstrings and `NotImplementedError` bodies. All phases code against them, and **any change goes through me**.
- `engine/protocol.py` — `EngineProtocol`:
  - Methods:
    - `load(path, start=0.0, paused=True, hwdec: bool=True)`, `play()`, `pause()`, `stop()`
    - `seek_absolute(s)`, `seek_relative(s)`, `frame_step()`, `frame_back_step()`
    - `set_speed(x)`, `set_volume(v)`, `set_mute(b)`
    - `set_audio_track(id|None)`, `set_sub_track(id|None)`, `set_sub_visible(b)`
    - `set_sub_margin(units)`
    - `show_osd(text, ms=1500)`, `info() -> dict` (hwdec-current, codec, size, dropped frames)
    - Rendering: `attach_render(get_proc_address)`, `render(fbo, w, h)`, `detach_render()`
  - Signals: `loaded(duration|None, audio: list[Track], subs: list[Track], default_aid, default_sid)`, `position(float)`, `paused_changed(bool)`, `ended(reason)`, `error(msg)`, `frame_ready()`
- `controller/playback.py` — `PlaybackController(engine, store, clock)`:
  - Methods: `open(path)`, `resume_answer(resume)`, `toggle_pause()`, `stop()`, `seek_by(s)`, `seek_to(s)`, `speed_up/down/reset()`, `set_speed(x)`, `cycle_audio()`, `cycle_sub()`, `toggle_subs()`, `select_audio(id)`, `select_sub(id|None)`, `volume_by(d)`, `set_volume(v)`, `toggle_mute()`, `frame_step()`, `frame_back_step()`, `reopen_software()`, `shutdown()`, `tick()`
  - Also: `set_force_software(b)`, `clear_recent()`, `remove_entry(key)`, `file_exists(entry)`
  - Signals: `resume_prompt(position, duration, title)`, `state_changed(PlayerState)`, `tracks_changed(audio, subs, aid, sid, subs_visible)`, `fatal(name)` (→ the start screen and the toast), `missing_file(entry)` (→ the File-not-found dialog), `recent_changed()`, `title_changed(str)`
- `core/overlay_visibility.py` — `OverlayVisibility(clock, idle_s=2.5)`:
  - Inputs: `mouse_moved_in_video()`, `mouse_left_video()`, `key_pressed()`, `set_paused(b)`, `set_hover_controls(b)`, `set_menu_open(b)`, `set_dragging(b)`, `tick()`
  - Outputs: `visible`, `cursor_visible`, and a callback/signal when they change
- `ui/timeline.py` signals: `seek_requested(float)`, `drag_started()`, `drag_moved(float)`, `drag_finished(float)`, `hover_changed(bool)`
- `ui/control_bar.py` signals: `play_pause, back30, fwd30, volume_changed(int), mute_toggled, audio_menu, sub_menu, speed_menu, fullscreen, hover_changed(bool)`; `menus.py` signals: `chosen(value)`, `opened()`, `closed()`
- `core/types.py`: `Track`, `FileKey(path, size, mtime)`, `PlayerState`.

## Render spike (proves the rendering approach before the UI is built; phase 2)
`spikes/render_spike.py`:
- `QOpenGLWidget` + `MpvRenderContext(api_type='opengl', opengl_init_params={'get_proc_address': …})`, with the proc address from `QOpenGLContext.currentContext().getProcAddress`
- mpv's update callback → a queued signal → `update()`; `paintGL` renders into `defaultFramebufferObject()`
- `vo=libmpv`, `hwdec=auto-copy-safe`
- One translucent rounded button over the video, fading in and out over 200 ms (a custom `opacity` property animated in `paintEvent`; `QGraphicsOpacityEffect` is avoided over GL)

Pass criteria:
- 4K HEVC 10-bit test file plays smoothly; the dropped-frame count stays flat
- the button stays crisp with no flicker in a window and fullscreen
- Space, F and Esc and double-click reach Qt; mouse movement is tracked
- mpv's OSD and subtitles (Arabic, Noto Naskh) draw into the frame
- the window resizes cleanly

If the spike fails: I (Opus) fix it before phase 4. Qt Quick (`QQuickFramebufferObject`) is the fallback, and switching to it needs your OK.

## mpv options (engine)
- Rendering: `vo=libmpv`, `hwdec=auto-copy-safe` (software fallback `hwdec=no`; a "force software" setting), `hr-seek=yes`
- Speed: `af=scaletempo2=min-speed=0.2:max-speed=5`, `keep-open=yes`. The margin around our 0.25–4× range means rounding can never mute audio at the end steps.
- Subtitle position: the controller sets the `sub-margin-y` property whenever OverlayVisibility changes (see "Subtitles follow the overlay").
- No mpv input of its own: `input-default-bindings=no`, `input-builtin-bindings=no`, `osc=no`, `input-cursor=no`, `input-vo-keyboard=no`
- Fonts: `osd-fonts-dir`/`sub-fonts-dir` = assets/fonts, `osd-font=Sora`, `osd-bold=yes`, `sub-font="Noto Naskh Arabic"`
- OSD: `osd-align-x=left`, `osd-align-y=top`, `osd-margin-x=26`, `osd-margin-y=22`, `osd-duration=1500`, `osd-font-size≈30` at 1080p (`osd-scale-by-window`), `osd-border-color=#000`

## Phases, models and token estimates
| # | Phase | Model | What gets done | Output tokens |
|---|---|---|---|---|
| A | Interface stubs | **Opus** | The stubs above + FakeEngine/FakeClock skeletons | ~10k |
| 0 | Setup | **Haiku** | venv; `pip install PySide6 python-mpv pytest pytest-qt pyinstaller`; download `libmpv-2.dll`, Sora + Noto Naskh Arabic (Google Fonts, OFL), and Lucide `volume-x` + `minimize` (ISC). **Downloads need your OK.** Render the 8 mockups to PNGs with headless Edge. | ~3k |
| 1 | Core + test media | **Sonnet** | `core/*`, including `OverlayVisibility`, with tests written test-first; `scripts/make_test_media.py` | ~22k |
| 2 | Engine + render spike | **Sonnet**, then an **Opus review** | Render spike, then PlayerEngine with the render context, frame-back-step debounce, thread-safe signals; `test_engine_media.py` | ~22k |
| 3 | Controller | **Sonnet**, then an **Opus review** | PlaybackController against FakeEngine; all controller tests | ~18k |
| 4a | Player view | **Sonnet** | theme/fonts/icons, header with menus, VideoSurface, overlay (scrim, timeline with hover tooltip, controls row, badges, tooltips), speed/subtitle/audio menus, OverlayVisibility wiring, fullscreen (no header/margin/radius), shortcuts | ~30k |
| 4b | Start screen, dialogs, header menus | **Sonnet** | start screen (grid, recent, drop zone, empty state), `ModalCard` → resume prompt + File-not-found dialog, error toast, header menus with the Recent submenu (`PopupMenu` header variant), drag and drop, Ctrl+O | ~24k |
| 5 | Integration & debug | **Opus** | run on test media, compare screenshots with the mockups, fix what's left | ~14k |
| 6 | Packaging | **Sonnet** | PyInstaller → `7enaishPlayer.exe`: DLL search path (`os.add_dll_directory`, `sys._MEIPASS`), Qt platform plugins, bundled fonts/icons, GL render in the frozen exe; run the exe on test media | ~10k |

How it runs:
- Phases run one at a time. Each subagent prompt gives the spec, UI spec, mockup and plan paths, the stubs, the files that phase owns, and "do not change the stubs; ask Opus".
- I review each phase myself before the next one starts: pytest and a diff review.

UI rules for phases 4a and 4b:
- Build **only** from the UI spec. Every color, size and radius comes from `theme.py` tokens taken from UI spec §2.
- No styling of my own. If something isn't in the UI spec or the mockups, I ask you.

**Token estimate:**
- Opus: about **37k output**
- Sonnet: about **127k output**
- Haiku: about **3k output**
- Total about 167k output, up from about 158k for the header menus, toast, File-not-found dialog and 3 more mockup comparisons.
- Input processed: Opus about 2–3M (cached); subagents together about 4–5M (mostly cached).
- Rough figures, ±30 %. Phases 2 and 5 carry the most risk.

## Test media (`scripts/make_test_media.py`)
Generated into `test_media/`, skipping files that already exist. Video uses `testsrc2` with a frame-number overlay; audio uses `sine`.
- `h264.mp4`: 1080p, GOP 48
- `hevc8.mkv`: HEVC Main
- `hevc10.mkv`: HEVC Main10
- `hevc4k10_longgop.mkv`: 3840×2160 HEVC Main10, keyint 250, 15 s
- `multi.mkv`: 2 audio tracks (ara "Arabic", eng "English") and 3 subtitle tracks (ara srt with Arabic text, eng srt, eng ass "SDH")
- `short20s.mp4` and `noaudio_nosubs.mp4`
- `corrupt.mkv` (random bytes) and `notvideo.mkv` (text)
- A copy at `test_media\أفلام عربي\فيلم 1.mkv`, with spaces in both the folder and the file name. In the Python source the path is built from `\u` escapes, and checked against the UTF-8 literal, so the source never depends on how a terminal or editor displays Arabic.

## Tests
**OverlayVisibility (FakeClock), one test per rule:**
- the mouse leaving the video hides at once
- 2.5 s with no mouse movement and no key press hides it, and the cursor hides too
- mouse movement over the video shows it and restarts the timer
- a key press shows it and restarts the timer
- never hides while: paused, hovering the controls, a menu is open (overlay menus **and** header menus), dragging the timeline
- leaving the video while one of those is true does not hide
- once the condition clears, the 2.5 s timer starts again
- the same rules apply in fullscreen

**Core:**
- speed steps and their limits
- identity change discards the old position
- the <30 s and >95 % rules
- duration `None`/0 → nothing saved, no division by zero
- track labels
- the watchdog
- store round-trips with Arabic/Unicode paths that contain spaces

**Controller with FakeEngine:**
- Resume prompt flow (load paused at 0 → prompt; Resume seeks then plays; Start over plays from 0)
- **Closing while the prompt is open does NOT overwrite the saved position**
- Saves every 5 s (fake clock), and on pause, stop, switching file and `shutdown()`
- Hardware failure:
  - an error or a stall → exactly one reload with `hwdec=False` at the last position, the OSD message, the per-file flag set
  - a second failure → `fatal("Can't play this file: <name>")`, back to the start screen, **not added to recent**
- A file with the software flag set opens in software directly
- The audio and subtitle choice (including Off) is restored per file
- No audio or no subtitle tracks → the audio button is hidden, the CC button is disabled, the menus show a disabled "None", and A/J do nothing
- Duration unknown or 0, and files shorter than 30 s → nothing saved
- `test_media\أفلام عربي\فيلم 1.mkv` passes through open, store and recent, and the window title is exactly **"فيلم 1.mkv — 7enaish"** (asserted on `title_changed`, and on `windowTitle()` in a pytest-qt UI test)
- **Subtitles follow the overlay:**
  - overlay visible → `engine.set_sub_margin` is called with the raised value
  - hidden → the default 22
  - a resize while visible → the value is recalculated
  - no repeat call when visibility doesn't change
  - `sub_margin()` is unit-tested at 720/800/1080/2160 px heights
- Recent holds at most 10 entries, newest first; Clear list empties it
- Opening a missing file sends `missing_file(entry)` and nothing is loaded; `remove_entry` deletes it from the store
- Force software decoding is on → the next `load` uses `hwdec=False`; the setting survives a restart
- `fatal` carries only the file name, which the toast shows in 600

**Engine with real mpv + test media (skipped if the DLL or media is missing):**
- Frame step forward and back, **separately on H.264 and on HEVC** (8-bit, 10-bit and 4K long-GOP), checked against the frame time
- Held `,` repeats are dropped
- `test_media\أفلام عربي\فيلم 1.mkv` loads
- **Speed limits with audio:** `hevc8.mkv` played at exactly 0.25× and 4×. The audio filter stays active, `audio-pts` advances, and the mpv log shows no muting from scaletempo2. The same check runs at 0.5, 1.5, 2 and 3×.
- The corrupt and non-video files produce an error
- `multi.mkv` lists 2 audio and 3 subtitle tracks with the right languages

## Verification
- `pytest` passes.
- The render spike passes its criteria before phase 4a starts.
- `python main.py "test_media\أفلام عربي\فيلم 1.mkv"`:
  - the controls appear over the video and auto-hide according to the rules
  - all shortcuts work, and the title shows `فيلم 1.mkv — 7enaish Player`
  - the resume prompt appears on reopen
  - killing the process with Task Manager keeps the position
- `corrupt.mkv` → message → back to the start screen, not added to recent.
- The app at 1280×800 is captured in 8 states matching the 8 mockups:
  - playing with the "+30 s" OSD
  - timeline hover with the speed menu at 1.5×
  - the subtitle menu on `multi.mkv`
  - the resume prompt
  - the start screen with 4 items
  - the File menu with the Recent submenu
  - the error toast after `notvideo.mkv`
  - the File-not-found dialog
- Each capture is compared with its `design/renders/*.png` side by side. Remaining differences are fixed, or listed for you if they come from the video content.
- `dist\7enaishPlayer\7enaishPlayer.exe` plays the test media with the overlay, fonts and icons working.

**Manual checklist for you on your PC (spec §9):**
- Listen at 0.25, 0.5, 1.5, 2, 3 and 4×.
- Real hardware decoding vs. forced software decoding.
- **Your own 4K long-GOP HEVC 10-bit file plays smoothly in `auto-copy-safe` mode**, with the dropped-frame count in the info overlay (`I`) staying flat.
- No overlay flicker in a window or fullscreen.
- Real Arabic subtitles show connected and right-to-left.
- Your multi-audio MKVs.
- Hardware failure cases (forced `hwdec=nvdec`, an unsupported profile).
