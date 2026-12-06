# 7enaish Media Player — Design (Version 1: the player)

*Date: 2026-12-04 · Owner: Mohamed · Updated 2026-12-04: name 7enaish, transparent controls, render API*

The look and the show/hide behaviour are specified in
`2026-12-04-7enaish-ui-spec.md`, which this document defers to for all UI details.

## 1. Intent

A personal video player for Mohamed's own watching on Windows. It should
give him the controls he wants close at hand: speed control, 30-second
jumps, and picking up where he stopped. It is **mainly a player**. A simple
**Edit mode** comes later as a second step, built on the same timeline.

**Success:** it plays his downloaded files (MKV, MP4, HEVC, files with
multiple audio tracks) without trouble, and he reaches for it instead of
VLC or other players.

## 2. Goals (Version 1)

### Playback
- Play/pause (button, `Space`, click on the video). Stop: saves the position,
  stops playback and returns to the start screen.
- Fullscreen: button, `F` or double-click on the video. `Esc` exits
  fullscreen (and does nothing outside fullscreen).
- Speed from 0.25× to 4× in steps: 0.25, 0.5, 0.75, 1, 1.25, 1.5, 1.75, 2,
  2.5, 3, 4. Keys: `[` slower, `]` faster, `Backspace` back to 1×. The current
  speed shows on the control bar and as a short on-screen message when changed.
- Speed and pitch are two separate things: the speed changes the playback
  rate, and **pitch correction** (mpv's `scaletempo2`, always on) keeps the
  voice at its normal pitch. Correction quality is expected to be very good up
  to about 2× and acceptable but noticeably worse at 3–4×. That is accepted,
  but it must be listened to and checked at each speed step (see section 9).
  `scaletempo2`'s speed limits must cover 0.25–4× so audio is never muted
  inside our range.
- Frame step (both pause first):
  - `.` **next frame:** mpv `frame-step`, frame-exact.
  - `,` **previous frame:** mpv `frame-back-step`. This works by jumping back
    to the previous keyframe and decoding forward, so it is precise but can be
    slow, mainly on long-GOP HEVC and 4K files. Precise seeking (`hr-seek`)
    must be on. Holding `,` down must not queue up dozens of slow steps: drop
    repeats while a back-step is still running.
  - H.264 and HEVC are tested separately (see section 9).

### Seeking
- `←`/`→`: 5 s back/forward (changed from 10 s on 2026-12-06 at the user's request). `Shift+←`/`Shift+→`: 30 s back/forward.
- On-screen buttons for −5 s and +5 s on the control bar.
- Timeline: click to jump, drag to scrub. Shows current time / total time.

### Audio
- Volume slider, `↑`/`↓` keys (±5 %), `M` mute. Volume and mute are
  remembered between sessions (the whole app, not each file).
- **Audio track selection** (moved into Version 1, because multi-audio files
  are part of the success criteria): an audio-track menu on the control bar
  listing each track by language and title (e.g. "Arabic — AC3 5.1",
  "English — Commentary"). `A` cycles through tracks. The file's own default
  track is used first; the chosen track is remembered per file together with
  the resume position.

### Subtitles (embedded tracks)
- **Embedded subtitle track selection** (moved into Version 1): a subtitle
  menu on the control bar listing each subtitle track inside the file by
  language and title (e.g. "Arabic", "English — SDH"), plus **Off**.
  `J` cycles through tracks, `V` shows/hides subtitles.
- The file's own default (or forced) track is used first; the choice,
  including Off, is remembered per file together with the resume position.
- Arabic subtitles must render correctly: connected letters, right-to-left.
- Loading external `.srt`/`.ass` files and changing subtitle size and timing
  stay in Step 2.

### Decoding
- Hardware decoding is tried automatically. With the OpenGL render API on
  Windows, direct D3D11 interop is not available, so the default is mpv
  `hwdec=auto-copy-safe` (D3D11VA/NVDEC decode on the GPU, frames copied back
  for display). It works on NVIDIA, Intel (Quick Sync is reached through
  D3D11VA) and AMD. The copy costs some bandwidth: 4K HEVC 10-bit playback must
  stay smooth on Mohamed's PC (section 9). If the builder finds a working
  zero-copy path, it may use it. mpv falls back to **software decoding** on its own when hardware
  decoding cannot start (init failure) or the codec/profile is not supported
  by the GPU. **This must not be assumed for errors during playback:** a GPU
  decoding failure mid-file may freeze the picture, show corruption, or end
  the file with an error instead of falling back cleanly.
- So the app adds its own safety net:
  - **Detect a failure:** the file ends with an error, or the picture stops
    advancing while playing (a watchdog: position not moving for a few
    seconds while not paused).
  - **Recover:** reopen the same file with `hwdec=no` at the last position
    and show a short message ("Switched to software decoding"). Only one
    automatic retry per file, so it never loops.
  - **Remember** that this file needs software decoding, so next time it opens
    that way directly.
  - A manual menu item, **"Reopen with software decoding"**, for problems the
    watchdog misses (e.g. green or corrupted frames).
- A setting to force software decoding, for a GPU driver that misbehaves.
- The decoder in use (hardware/software) can be seen in a small info
  overlay (e.g. key `I`), so problems can be diagnosed.

### Resume ("remember where I stopped")
- The position of each file is saved every 5 seconds while playing, and also
  when pausing, stopping, switching file or closing the app, so it survives a
  crash.
- When a file with a saved position is reopened, the video waits paused and
  a prompt appears: **"Resume from 42:10?"** with *Resume* (the default
  button) and *Start over*. `Enter` = Resume, `Esc` = close the prompt and
  start from the beginning. There is **no** automatic resume.
- **File identity** = full path **+ file size + last-modified time**. If the
  path matches but the size or modified time differs, the file is treated as
  a new file and the old saved position is discarded, so a different file with
  the same name never resumes at a wrong position.
- Nothing is saved if you stopped in the first 30 seconds.
- If you passed 95 % of the file, it is marked **finished** and starts from
  the beginning next time.

### Start screen and opening files
- Shown when no video is playing. Main item: a **"Continue watching"** list
  of recently watched files, each with name, progress bar, time left and
  date watched. Click to continue. An item can be removed from the list.
  A finished file drops out of "Continue watching" but stays in recent files.
- Open a file: `Ctrl+O` / Open button, drag and drop onto the window, or the
  Recent files menu.
- The app accepts a file path on the command line, so Windows "Open with →
  this player" and double-click (once associated) work.
- A file that no longer exists shows a clear message and can be removed from
  the list.

### Look and feel
- App name **7enaish Player** (by Henaish). Dark theme. Full details in the UI spec.
- **Controls are transparent, drawn on top of the video** (over a dark
  gradient), YouTube-style.
- **Auto-hide (window and fullscreen):** the controls and the cursor hide
  when the mouse leaves the video, or after 2.5 s without mouse movement or a
  key press. They show again on mouse movement over the video or any shortcut.
  They never hide while paused, while the mouse is over the controls, while a
  menu is open, or while dragging the timeline.
- Short on-screen messages for actions (e.g. "Speed 1.5×", "+30 s",
  "Volume 70 %").
- Interface text in English.

## 3. Non-goals for Version 1
Planned for later; not built now:
- **Step 2 (player additions):** external subtitle files (`.srt`/`.ass`),
  subtitle size and timing, playlists (next/previous, repeat, shuffle),
  screenshot, bookmarks, A–B loop, timeline thumbnail preview, jump to typed
  time.
- **Step 3 (Edit mode):** see section 7.

Not planned at all: network streams/URLs, media library management, online
features, Linux or Mac versions.

## 4. Anti-goals (failures even if it "works")
- Losing the saved position after a crash or forced close.
- Failing to play common downloaded formats (MKV, HEVC, AC3/DTS audio).
- Pitch-shifted ("chipmunk") voice at higher speeds.
- Ever modifying the original video file (this matters most once editing
  exists).

## 5. Constraints
- **Platform:** Windows 10/11 only.
- **Stack:** Python + PySide6 (Qt) for the interface, **libmpv** as the
  playback engine via the `python-mpv` package.
- **Video rendering: mpv's render API (OpenGL), not window embedding (`wid`).**
  Qt owns the surface (e.g. a `QOpenGLWidget` or a Qt Quick item) and mpv
  renders frames into it through `MpvRenderContext`. This is required so Qt can
  draw the transparent controls over the video without flicker. It also means
  mpv never owns a native child window, so keyboard and mouse events reach Qt
  normally. Prove it with a minimal window (video + one translucent button +
  a fade) before building the full UI.
- **Packaging:** `7enaishPlayer.exe` built with PyInstaller, with the mpv DLL
  (`libmpv-2.dll`) bundled. PyInstaller cannot build a Windows `.exe` from
  Linux, so the packaging step runs on Mohamed's Windows PC.
- **Licensing:** personal use, so no licensing concern. If it is ever
  distributed, revisit the mpv/python-mpv licenses (GPL/LGPL).

## 6. Approaches considered
| Approach | Trade-off | Decision |
|---|---|---|
| **A. Python + PySide6 + libmpv** | Plays almost any format, GPU decoding, exact frame stepping, pitch kept at speed. Needs the mpv DLL bundled. | **Chosen by Mohamed** |
| B. Python + PySide6 + Qt Multimedia only | Fewest dependencies, but formats depend on Windows codecs (some MKV/HEVC fail), weaker frame stepping, no built-in subtitles. | Rejected: too limiting for a daily player |
| C. Electron/Tauri + HTML5 video | Easiest pretty interface, but browser codec limits and slow in-browser editing. | Rejected: poor fit for playing downloaded files |

**Video rendering inside A** (decided after the UI design):
| Option | Trade-off | Decision |
|---|---|---|
| Embed mpv's window (`wid`) | Simplest, zero-copy hardware decoding; but nothing from Qt can be drawn over the video, and mpv's window can swallow keyboard/mouse input | Rejected: transparent controls are required |
| **mpv render API into a Qt OpenGL surface** | Qt draws transparent controls over the video; input goes to Qt. Hardware decoding in copy mode, more setup | **Chosen** |
| mpv's own on-screen controller (Lua) | Transparent for free, but the controls live in Lua inside mpv, far from the Python app logic | Rejected |

libVLC is a near-equivalent of A. mpv was preferred for cleaner frame
stepping and Python control.

## 7. Edit mode (Step 3, for reference only; not in Version 1)
Captured now so Version 1 does not block it:
- An **Edit** button on the player opens edit mode.
- A thumbnail strip with the audio waveform underneath, **locked together**,
  so any cut removes video frames and their audio.
- Frame-exact selection (`,`/`.`, `I`/`O`, drag), `Delete` removes the
  selection, `S` splits at the current frame.
- Options apply to the selection, or to the whole video if nothing is
  selected: cut, mute, speed, volume, rotate, crop; later extract audio,
  compress/resize, convert format, GIF, join clips, burn subtitles.
- Undo/redo, live preview that skips the cut parts.
- **Save as…** always writes a new file (via FFmpeg, re-encoding for
  frame-exact cuts), with a progress bar.

**What Version 1 must allow:** the timeline should be a separate component
that edit mode can extend later, and playback logic should be separate from
the interface so edit-mode preview can reuse it.

## 8. Left to the builder
- Code structure and module split, within the separation asked for in
  section 7.
- How resume data is stored. Suggested: a small SQLite file in
  `%APPDATA%\7enaish\`, keyed by path + size + modified time (section 2).
- Visual styling is NOT left to the builder: follow the UI spec.
- Exact mpv option values beyond those named in section 2.
- The testing approach. Logic like resume rules and speed steps should be
  testable without a window.

## 9. Must be tested
A small set of real test files covering:
- **H.264** (MP4) and **HEVC** 8-bit and 10-bit (MKV), including one 4K
  long-GOP HEVC file: frame step forward and back on each, separately.
- **Speed:** listen at 0.25, 0.5, 1.5, 2, 3 and 4× with speech; the voice
  keeps its pitch and audio never cuts out.
- **Hardware decoding** on Mohamed's PC, then forced software decoding: both
  play the same files. 4K long-GOP HEVC 10-bit plays smoothly in
  `auto-copy-safe` mode (no dropped frames shown in the info overlay).
- **Overlay:** the controls stay crisp over the video with no flicker, in a
  window and fullscreen; the show/hide rules of the UI spec hold.
- **Hardware decoding failures**, each handled without a stuck player:
  - *Init failure:* force a hardware decoder the PC does not have (e.g.
    `hwdec=nvdec` on a non-NVIDIA GPU, or with the GPU driver disabled).
  - *Unsupported codec/profile:* a file the GPU cannot decode (e.g. HEVC
    4:4:4 or AV1 on a GPU without support).
  - *Failure during playback:* hard to cause for real, so simulate it in code
    (inject an error event / a stalled position) and also try a file with a
    corrupted section.
  - *Reopen with `hwdec=no`:* after each failure above, the file reopens in
    software at the right position, and the per-file memory works.
- **A multi-audio MKV:** all tracks listed and switchable; choice remembered.
- **An MKV with several embedded subtitle tracks, including Arabic:** all
  listed, switchable and turn-off-able; choice remembered; Arabic shows
  connected and right-to-left.
- **Resume:** crash/forced close keeps the position; a different file saved
  under the same name does not resume; the <30 s and >95 % rules.
