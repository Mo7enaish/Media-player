# 7enaish Player: UI Specification (Version 1)

*Date: 2026-12-04 · Goes with `2026-12-04-media-player-design.md` · Approved by Mohamed*

This file describes how the player must **look and behave**. Build the UI from it.
Do not invent your own styling. Mockups of each screen are in `design/mockups/`: plain HTML files you can open
in a browser to see the screen, with the exact values in their styles. Where this
file and a mockup disagree, this file wins.

## 1. Name
- Brand **7enaish**, product **Player**: the app is **7enaish Player**.
  Made by **Henaish** (the publisher). Future products follow the same pattern
  (e.g. "7enaish PDF").
  *2026-12-06: briefly renamed "7 Player", then settled on "7enaish Player" at
  the user's request.*
- Logo: "7enaish" in Sora 600, 15 px (the "7" in `accent`, the rest in `text`),
  a space, then "Player" in Sora **400**, `muted`.
- Executable: `7enaishPlayer.exe`. Window title: `<file name> — 7enaish Player`
  while playing, `7enaish Player` on the start screen.
- Data folder: `%APPDATA%\7enaish\` (unchanged, so nothing has to move).
- "Made by Henaish" appears as the publisher in Windows (Settings → Apps, the
  installer, the exe's file properties: CompanyName "Henaish",
  ProductName "7enaish Player") and in an **About** dialog. It is not shown in
  the main UI.
- **About** (Settings menu → "About 7enaish Player", last item after a
  separator): a dialog in the resume-prompt card style (§6), 360 px wide,
  centered: the logo at 28 px, "Version <x.y.z>" (13 px `muted`),
  "Made by Henaish" (13 px `text`), and one **OK** button (`accent`, default;
  Enter/Esc close it).

## 2. Tokens

| Token | Value | Use |
|---|---|---|
| `bg` | `#0E0F16` | window background |
| `surface` | `#191B25` | menus, dialog, pills |
| `surface-2` | `#22253A` | selected menu item, active button background |
| `border` | `#262939` | menu and dialog border (1 px) |
| `track` | `#2C2F42` | unplayed timeline, volume track |
| `text` | `#EEF0F6` | main text, icons |
| `muted` | `#9A9FB2` | secondary text, inactive icons |
| `accent` | `#2DD4BF` | progress, knob, primary button, selected item, badges |
| `on-accent` | `#0E0F16` | text and icons on accent |
| `warn` | `#F2A65A` | "File not found" |
| scrim | `rgba(0,0,0,0)` → `rgba(0,0,0,0.72)` top→bottom | behind the controls on the video |

- **Font:** Sora (400, 500, 600), bundled with the app (SIL OFL). Use tabular
  numbers for all times.
- **Subtitle font:** Noto Naskh Arabic 600 for Arabic. It must render connected
  and right-to-left. Set it as mpv's `sub-font` and bundle it.
- **Icons:** use the SVG paths in the mockups as they are (1.8 px stroke,
  round caps). Only the two icons the mockups don't contain come from Lucide
  (ISC license): `volume-x` (muted) and `minimize` (exit fullscreen). Draw them
  with the same 1.8 px stroke.
- **Radii:** buttons 10, menus 14, dialog 20, video 18, cards 14.
- **Motion:** every state change animates. Durations, easings and the full
  list are in **§11 Motion**, which overrides any older duration in this file.

## 3. Player window layout

```
┌──────────────────────────────────────────────────────────────┐
│ 7enaish Player  File  Playback  Settings           file.mkv   │  header 52 px (bg)
│ ┌──────────────────────────────────────────────────────────┐ │
│ │ Speed 1.5×                                    (mpv OSD)  │ │
│ │                                                          │ │  video: margin 0 16 16,
│ │                  [ video ]                               │ │  radius 18
│ │            هل تتذكر أين توقفنا آخر مرة؟   (mpv subs)    │ │
│ │ ░░░░░░░░░░░░░░░░ scrim ░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░ │ │
│ │ ━━━━━━━━━━━━━●──────────────────────────────────────────  │ │  timeline
│ │ ⏸  ⟲30  30⟳  🔊━━━  42:10 / 1:48:32       CC  ⚙1.5×  ⛶ │ │  controls 56 px
│ └──────────────────────────────────────────────────────────┘ │
└──────────────────────────────────────────────────────────────┘
```

- **The controls are drawn transparently on top of the video**, over a scrim
  (gradient, 48 px fade-in above the timeline). This requires the video to be
  rendered by Qt through mpv's render API (see the design doc, section 5).
- In fullscreen, the header is hidden and the video fills the screen with no
  margin and no radius. The same overlay sits at the bottom.
- **Audio mode (§13) has no overlay at all** (changed at the user's request 2026-12-08): no scrim, timeline or controls row here; its controls live in the stage under the waveform (§13.15) and never hide.

### 3.1 Timeline
- Inset 16 px left and right inside the video. Hit area 14 px tall.
- Normal: track 3 px (`track`), played part in `accent`, knob 12 px `accent`.
- Hover: track grows to 5 px and the knob to 14 px. A light fill
  (`rgba(238,240,246,0.35)`) runs from the knob to the cursor. A tooltip above
  the cursor shows the time under it ("1:07:18"): `surface` background,
  `border`, radius 8, 12 px 600.
- Click jumps there; drag scrubs.

### 3.2 Controls row (56 px, padding 0 12 px, all icons in `text`)
Left, in order:
1. **Play/Pause**: 44×44, icon 24 px filled. No colored circle.
2. **Back 5 s** and 3. **Forward 5 s**: 44×44, icon 26 px with "5" (9 px 600) inside. The value is `theme.SKIP_BUTTON_S`; the signals keep the contract names `back30` / `fwd30`.
   *Changed from 30 s to 5 s on 2026-12-06 at the user's request; the Left/Right keys were also changed from 10 s to 5 s (Shift+Left/Right stay 30 s).*
4. **Volume**: icon button 44×44 plus a 64×3 px slider (`track`, filled in `text`).
   Muted shows the `volume-x` icon.
5. **Time**: `42:10` in `text` + ` / 1:48:32` in `muted`, 13 px.

Right, in order:
1. **Audio track**: shown **only when the file has more than one audio track**.
   Icon `audio-waveform`. Opens the audio menu.
2. **Subtitles (CC)**: always shown, enabled whenever a video is open (changed 2026-12-06, see section 12; it was disabled with no tracks). When subtitles are on, a 2 px `accent` underline sits under the icon.
   Opens the subtitle menu.
3. **Settings ⚙**: opens the speed menu. When the speed is not 1×, a badge sits
   on the icon's top right showing the speed ("1.5×"): `accent` background,
   `on-accent` text, 9 px 700, radius 4.
4. **Fullscreen**: `maximize` / `minimize`.

Every button has a hover tooltip with its name and shortcut, e.g.
"Back 5 s" (the skip buttons have no shortcut of their own). Buttons never take keyboard focus.

### 3.3 Show/hide rules (overlay and cursor)
- **Hide** (fade out 250 ms, §11) when:
  - the mouse leaves the video area: hide immediately;
  - **2.5 s** pass with no mouse movement and no key press. The mouse cursor
    also hides while over the video.
- **Show** when the mouse moves over the video, or any shortcut key is pressed.
  Each restarts the 2.5 s timer.
- **Never hide** while: playback is **paused**; the mouse is over the controls;
  a menu is open; the timeline is being dragged.
- **Instant play/pause** (changed at the user's request 2026-12-08; the old release / double-click-interval wait felt late): Space toggles play/pause on **key press**; a click on the video toggles on the **button press**. Nothing waits for a release or for the double-click interval. A **double-click** is fullscreen and puts play/pause back (the first press already toggled; the second toggle is silent), so the net play state is unchanged. A drag past the 6 px slop is not a click: the press toggle is taken back silently. A hold never toggles on release. Claude's calls: the ENDED state replays from the start (flash: play); the control-bar play button does not flash (it already shows the state); the Windows media Play/Pause key toggles like Space.
- Hold Space or hold the left mouse button on the video (over 300 ms) = 2x while held, restored on release; since 2026-12-08 the press has already toggled, so at 300 ms the hold wins: it makes sure the video is **playing** (a pause caused by this press is undone silently, any running flash is removed, no play flash) and starts the 2x; at 2x or faster it only ensures playing. The release restores the speed and never toggles. Space auto-repeat is ignored. Added at the user's request 2026-12-06. A small persistent "2× ▸▸" indicator sits at the top-centre of the video for as long as the hold lasts (see section 5); changed at the user's request 2026-12-06. Counts as activity.
- The same rules apply in the window and in fullscreen. In the window, the
  header always stays visible.
- These show/hide and cursor rules apply to video only; in audio mode nothing auto-hides and the cursor stays visible (§13.9).

## 4. Menus (speed, subtitles, audio)
- A popup above its button, right-aligned to it, 8 px gap. Widths: speed
  190 px, subtitles and audio 260 px. `surface`, 1 px `border`, radius 14,
  padding 6–8, shadow `0 18px 48px rgba(0,0,0,0.5)`.
- Header in small caps: "PLAYBACK SPEED" / "SUBTITLES" / "AUDIO", 11 px,
  letter-spacing 0.8 px, `muted`.
- Items: 32 px (speed) or 40 px (tracks) tall, radius 8–10, 13 px. The selected
  item has a `surface-2` background, `accent` text and a check icon.
- **Speed:** 0.25×, 0.5×, 0.75×, Normal, 1.25×, 1.5×, 1.75×, 2×, 2.5×, 3×, 4×.
- **Subtitles:** "Off" first, then each track by label (e.g. "Arabic",
  "English" with "SDH" in `muted` on the right). Footer line in `muted`:
  "J next track · V show/hide".
- **Audio:** each track by label (e.g. "Arabic — AC3 5.1"). Footer: "A next track".
- Esc or a click outside closes the menu.

### 4.1 Header menus (File, Playback, Settings)
- Same look as the menus above (`surface`, 1 px `border`, radius 14, padding 6,
  same shadow, 32 px items, radius 8, 13 px). They open **below** their header
  button, left-aligned to it, 4 px gap, 240 px wide. While a menu is open, its
  header button has a `surface-2` background and `text` color.
- Item layout: label on the left; the shortcut on the right in `muted` 12 px.
  A submenu shows a chevron `›` on the right and opens to the right, top-aligned
  with its item. Hover = `surface-2` background. Separators: 1 px `border`,
  margin 4 px 6 px. Disabled items: 45 % opacity. Checkable items show a check
  icon on the left (16 px slot) when on.
- **File:** Open… `Ctrl+O` · Open folder… · Open subtitle file… (added at the user's request 2026-12-06; disabled with no video open; native dialog: .srt .ass .ssa .vtt .sub + All files) · Recent files › · ─ · Exit `Alt+F4`.
  *Recent files* submenu: header "RECENT FILES" (small caps like §4), up to 10
  files by name, ─, Clear list. Width 300 px.
- **Playback** (items disabled when no file is open): Play/Pause `Space` ·
  Stop · ─ · Faster `]` · Slower `[` · Normal speed `Backspace` · ─ ·
  Next frame `.` · Previous frame `,` · ─ · Fullscreen `F` · Show info `I` · ─ ·
  Reopen with software decoding.
- **Settings:** Force software decoding (checkable).
  Then a separator and **Forget settings for this folder** (clears the
  remembered speed, audio and subtitle preference of the current course
  folder; disabled when no file is open or that folder has nothing saved).
  After clicking it, the OSD shows "Folder settings cleared".
  Then a separator and **About 7enaish Player** (last item, opens the About
  dialog of §1; always enabled).

## 5. On-screen messages (mpv OSD)
Drawn by mpv (`show-text`), top-left of the video, 26 px from the left and
22 px from the top. Sora 600, about 30 px at 1080p, white with a black border.
Shown for 1.5 s. Exact texts are in the design doc and the plan, e.g.
"Speed 1.5×", "+30 s", "−5 s", "Volume 70 %", "Muted", "Subtitles: Off",
"Audio: Arabic — AC3 5.1", "Switched to software decoding". While Space or the left button is held, a persistent "2× ▸▸" indicator is drawn at the TOP-CENTRE of the video (same font, size and border; the arrows are drawn shapes) and removed on release or any cancel; it replaces the earlier one-shot "Speed 2× · hold" text, changed at the user's request 2026-12-06. Nothing is saved.

## 6. Resume prompt
- A modal over the paused player. The window is dimmed with
  `rgba(8,9,13,0.62)`.
- Card: 400 px wide, `surface`, 1 px `border`, radius 20, padding 26/26/22,
  shadow `0 24px 60px rgba(0,0,0,0.5)`.
- Title "Resume from 42:10?" 19 px 600. Under it, in `muted` 13 px:
  "<title> · 1:06:22 left". Then a 4 px progress bar at the saved position.
- Buttons, right-aligned, 42 px tall, radius 21:
  - **Start over** (`surface-2`) with a small "Esc" hint.
  - **Resume** (`accent`, `on-accent`, default button) with a small "Enter" hint.

## 6.1 Errors and notices
- **On the player screen**, notices use the mpv OSD (§5), e.g. "Switched to
  software decoding".
- **Errors with no choice to make** use a **toast on the start screen**:
  "Can't play this file: <name>" (after the one software retry fails and the
  app returns to the start screen).
  - Bottom-center, 28 px from the bottom, 44 px tall, padding 0 18 0 14,
    radius 22, `surface`, 1 px `border`, shadow `0 12px 32px rgba(0,0,0,0.45)`.
  - A warning-triangle icon, 18 px, in `warn`. Text 13 px in `text`, with the
    file name in 600.
  - Visible 4 s, then a 200 ms fade. Clicking it dismisses it. A new toast
    replaces the current one.
- **"File not found"** needs a choice, so it uses a **dialog in the resume
  prompt's style** (§6): warning icon + title "File not found";
  body in `muted` 13 px: `"<name>" was moved, renamed or deleted.`; buttons
  **Cancel** (`surface-2`, "Esc") and **Remove from list** (`accent`, default,
  "Enter").

## 7. Start screen
- Same header. Content padding 28 / 40 / 32.
- Row: **"Continue watching"** (26 px 600) on the left, **Open file** button on
  the right (`accent`, 40 px, radius 20, plus icon).
  - **Open folder** pill immediately left of it (10 px gap): same 40 px / radius 20 / padding / font, `surface-2` background, `text` colour, folder icon; opens the folder picker (same as Ctrl+Shift+O). Both pills share the hover wash / press scale of the header buttons. Added at the user's request 2026-12-06.
- **4-column grid of cards** (gap 24). Each card:
  - a 16:9 thumbnail, radius 14, with a 4 px progress bar along its bottom
    edge in `accent`;
  - the title (14 px 600, one line, ellipsis);
  - "<time> left · <Today | Yesterday | YYYY-MM-DD>" (12 px `muted`);
  - a × "Remove from list" button.
  Thumbnail = a frame grabbed at the saved position (builder's call how; a
  plain `surface` box is acceptable for V1).
  Thumbnails are real video frames now (aspect-fill, clipped to the radius, progress bar on top; plain `surface` box until the frame is ready or if none can be made), added at the user's request 2026-12-06.
- Below, in two columns:
  - **Recent**: rows 48 px, `#14151E`, radius 10, with a file icon, name, and
    status on the right ("Finished · date" in `muted`, or "File not found" in `warn`);
  - **Drop zone**: 1.5 px dashed `#2C2F42`, radius 16, upload icon,
    "Drop a video here or press **Ctrl+O**".
- With nothing watched yet, show only the heading, the Open file button and a
  large drop zone.
- **More than 4 items:** the row stays **4 cards wide** and scrolls sideways.
  Two round arrow buttons (36×36, radius 18, `surface`, 1 px `border`,
  14 px chevron in `text`) sit in the heading row, just left of the
  **Open folder** pill, gap 8. Each click scrolls by one page (4 cards) with a
  300 ms `enter` slide (§11). An arrow at the end of the row is disabled
  (45 % opacity). With 4 items or fewer, the arrows are hidden.
  Horizontal scroll (touchpad sideways swipe, tilt wheel, Shift + vertical wheel) pages exactly like the arrows: one gesture = one page, same slide, same end clamping; only with more than 4 items; a plain vertical wheel is unaffected. Added at the user's request 2026-12-06.

## 8. Mockups in `design/mockups/`
| File | Shows |
|---|---|
| `player-overlay.html` | Player playing: transparent controls over the video |
| `player-speed-menu.html` | Timeline hover tooltip + speed menu open |
| `subtitle-menu.html` | Subtitle menu open; audio button shown (file with 2 audio tracks) |
| `resume-prompt.html` | Resume prompt over the paused player |
| `start-screen.html` | Start screen |
| `header-menu.html` | File menu open with the Recent files submenu |
| `error-toast.html` | "Can't play this file" toast on the start screen |
| `file-not-found.html` | "File not found" dialog |
| `playlist-motion.html` | **Interactive:** playlist panel open + every §11 animation (click around) |
| `start-folder.html` | Start screen with a folder card |

All player mockups use the final transparent overlay.

## 9. Playlist (folder playback)

### 9.1 Controls row additions (only while a playlist is active)
- **Previous** and **Next** buttons sit either side of Play/Pause:
  `[Previous] [Play/Pause] [Next] [−5] [+5] [Volume] [Time]`. 44×44, icon 20 px
  (filled triangle + bar, 1.8 px stroke). Tooltips "Previous (P)", "Next (N)".
  Previous is disabled on the first file and Next on the last.
- A **Playlist** button (list-with-play icon, 21 px) is the first item of the
  right group: `[Playlist] [Audio?] [CC] [⚙] [Fullscreen]`. Tooltip
  "Playlist (L)". While the panel is open it has the `rgba(255,255,255,0.12)`
  active background.
- With a single file (no playlist) none of these three buttons are shown.
- In audio mode (§13.15) these buttons are placed differently: Previous/Next flank the centre group, the Playlist button sits at the stage's top-right.

### 9.2 Playlist panel
- Docked inside the video area on the right: `top 0, right 0, bottom 84 px`
  (it stops above the controls row), **360 px** wide. Background
  `rgba(25,27,37,0.97)`, 1 px `border` on its left, bottom-left radius 14.
  The controls stay visible while it is open (§3.3: it counts as an open menu).
- **Header** 64 px, bottom border 1 px `border`, padding 0 8 0 18: "Playlist"
  15 px 600; under it "<folder name> · 6 / 8" in 12 px `muted`; a 40×40 close ×
  on the right (tooltip "Close playlist (L)").
- **List** scrolls (padding 6 8 10). The current item is scrolled into view
  when the panel opens.
  - **Section header** for each subfolder, in natural order: 11 px,
    letter-spacing 0.8 px, `muted`, upper case, padding 12 10 6 (e.g.
    "SECTION 2 · NEURAL NETWORKS" = the subfolder's name). No header when the
    folder has no subfolders.
  - **Row** 52 px, radius 10, padding 0 10, gap 12:
    - a 26 px column with the file's leading number in 12 px `muted` (or the
      row index if the name has no number); the current file shows ▶ in `accent`;
    - title = file name without its leading number and extension, 13 px, one
      line, ellipsis. Current: `accent`, 600. Watched (finished): `muted`.
      Otherwise `text`;
    - meta line 11 px `muted`: "Watched · 12:40", or "41:05 · 39%" for a
      started file, or just the duration;
    - on the right, a 36×3 px progress bar (`track`, filled `accent`) only for
      started, unfinished files.
    - Hover `#1F2231`; current row `surface-2`.
  - Click a row = play that file (with the resume rules of the design doc).
- **Footer**: top border 1 px `border`, padding 10 18 12, 11 px `muted`:
  "N next · P previous · L close".
- Header text: the window header shows "<file name> · 6 / 8" on the right.

## 10. Folder card (start screen)
- A folder appears as **one card** in "Continue watching", same size as a file
  card, with a **stack effect**: two plates behind the thumbnail, offset up
  5 px (inset 8 px left/right, `#272A3D`, radius 13) and 10 px (inset 16 px,
  `#1E2131`, radius 12).
- Thumbnail = the next file's thumbnail, a real frame of that file now (front plate only), added at the user's request 2026-12-06. Bottom-right pill: list icon +
  "8 videos", 24 px tall, radius 12, `rgba(14,15,22,0.85)`, 11 px 600.
  The 4 px bar along the bottom shows folder progress (finished ÷ total).
- Title = folder name (14 px 600). Meta: "6 / 8 · Next up: <next title>"
  (12 px `muted`, ellipsis). × removes it from the list. Click = open the
  playlist at the next unfinished file.
- In **Recent** a folder row shows the folder name with a folder icon and
  "Folder · 8 videos" as its status.

## 11. Motion

Animations must run at 60 fps and never block input. Drive them with
`QVariantAnimation`/`QPropertyAnimation` on custom-painted values (no
`QGraphicsOpacityEffect` over the GL surface). A new state interrupts a running
animation from its current value, never from the start.

Every animation honors Windows "Animation effects" app-wide: with it off each one is instant with the same end state (added at the user's request 2026-12-06). All animations run on the one shared driver in `hplayer/ui/motion.py`, which is what applies the setting.

**Easing tokens:** `enter` = cubic-bezier(0.2, 0, 0, 1) (fast start, soft
landing) · `exit` = ease-in · `spring` = cubic-bezier(0.34, 1.56, 0.64, 1)
(small overshoot, badges only).

| What | Enter | Exit |
|---|---|---|
| Overlay (scrim + timeline + controls) show / hide (§3.3) | opacity 0→1, 150 ms, ease-out | 1→0, 250 ms, `exit` |
| Cursor hide | with the overlay hide | — |
| Dropdown menus (speed, subtitles, audio, header menus) | opacity 0→1 + translateY 6→0 px + scale 0.96→1, **160 ms**, `enter`, scaling from the corner nearest its button (header menus: top-left; overlay menus: bottom-right) | opacity + translateY 6 px + scale 0.96, **100 ms**, `exit` |
| Submenu (Recent files) | opacity + translateX −8→0 px, 140 ms, `enter` | 100 ms, `exit` |
| Menu item / row hover | background 80 ms | 80 ms |
| Playlist panel | opacity 0→1 220 ms + translateX 24→0 px 240 ms, `enter` | opacity + translateX 24 px, 160 ms, `exit` |
| Button hover | background `rgba(255,255,255,0.10)`, 100 ms | 100 ms |
| Button press | scale 1→0.92 on press, back on release, 80 ms | — |
| Play ↔ Pause icon | cross-fade + the incoming icon scales 0.6→1, 140 ms, `enter` | — |
| Settings gear while its menu is open | rotates 45°, 240 ms, `enter` | back to 0°, 240 ms |
| Speed badge appears / changes | opacity 120 ms + scale 0.6→1, 200 ms, `spring` | opacity + scale 0.6, 120 ms |
| Timeline hover | track 3→5 px, knob scale 0.86→1, 120 ms ease-out | 120 ms |
| Volume slider | hidden (0 px wide) until the volume button or slider is hovered or dragged; widens to 64 px in 160 ms, `enter`; stays while hovered | narrows in 160 ms after the pointer leaves |
| ±30 s / ±5 s feedback | a 120 px dark circle (`rgba(0,0,0,0.45)`) with "+30 s" / "−30 s" (17 px 600) in the middle-right / middle-left of the video: opacity + scale 0.8→1, 180 ms `enter`; hold 370 ms | fade 180 ms |
| Play / pause flash (added at the user's request 2026-12-08) | centre of the video: a 96 px circle `rgba(0,0,0,0.45)` with the **new** state's icon (⏸ two bars / ▶ triangle, drawn shapes, 40 px, white): opacity 0→1 and scale 0.8→1, 120 ms `enter` | then opacity 1→0 and scale 1→1.1, 350 ms (Claude's call: ease-out). Shown on every user toggle (Space, click, Playback menu, media key); **not** when the 2x hold starts, not for programmatic pauses (end of file, resume prompt, stop, focus), **not in audio mode** (the big play button shows the state). A new toggle restarts it with the new icon. Painted in a transparent child above the video (no graphics effect), takes no mouse, never shows the controls. Windows animation effects off: shown statically for 350 ms, then hidden |
| Start screen ↔ player | cross-fade 200 ms; the incoming view also scales 0.98→1, `enter` | — |
| Toast | opacity + translateY 16→0 px, 220 ms, `enter` | opacity 180 ms, `exit` |
| Dialogs (resume, file not found) | backdrop opacity 180 ms; card opacity + scale 0.96→1, 200 ms, `enter` | 140 ms, `exit` |
| Start-screen card hover | translateY 0→−2 px + thumbnail brightness 1→1.08, 150 ms, `enter` | 150 ms |

The canvas prototype `design/mockups/playlist-motion.html` shows most of these
live (open it in a browser and click around): menu, panel, play/pause, gear,
badge, timeline hover, volume slider, ±30 bubbles, overlay auto-hide.


## 12. External subtitles

**APPROVED by the user 2026-12-06** (proposed by Claude the same day). Decisions: all recommendations of the design doc §14 accepted, with these changes: (1) File menu gains "Open subtitle file…" after "Open folder…"; (2) encoding "Auto" order: strict UTF-8 (with/without BOM), then UTF-16, then Windows-1256 when the bytes decode into mostly Arabic letters, only then mpv detection. Popup yes, CC button enabled without tracks, "External" tag, no Playback submenu, keys Z/X, -/=, Shift+Backspace, 7-row cap, OSD-only errors on the player screen, Missing look and §5 OSD style as written.

Goes with `2026-12-06-external-subtitles-design.md` (behaviour, file matching, encodings, memory). This section only defines how it looks. There is **no new button** in the controls row: everything hangs off the existing CC button and menu (§3.2, §4), three keys, and the drop onto the player. Where a value is not given here it is the one of the existing menu it extends (`track` variant, §4, `theme.MENU_METRICS["track"]`).

### 12.1 Subtitle menu (extends §4 "Subtitles")
Same popup as before: above the CC button, right-aligned, 8 px gap, width 260, `surface`, 1 px `border`, radius 14, padding 8, shadow `0 18px 48px rgba(0,0,0,0.5)`, item 40 px, gap 2, radius 10, 13 px.

Order, top to bottom:
1. Header "SUBTITLES" (unchanged).
2. **Off**, then the file's **embedded** tracks (unchanged), then the **external** rows. No separator between embedded and external: the `External` tag tells them apart.
3. Separator (1 px `border`, margin 6 px 4 px).
4. Action rows (same 40 px height, no check slot is used but the 16 px slot is kept so labels align with the track names):
   - **Add subtitle file…**: `plus` icon 16 px in `muted` in the slot, label in `text`. Opens the native file dialog.
   - **Adjust timing and size…**: `sliders` icon 16 px (same stroke) in the slot, label in `text`, chevron `›` on the right in `muted`. Opens the popup of §12.2. When the current subtitle state is not 0 s / 100 %, the right side shows the value in `accent` 12 px (`+0.3 s · 110 %`) instead of the chevron.
5. Footer in `muted` (unchanged): "J next track · V show/hide".

**External row** (36 px of content in the 40 px row):
- Check slot 16 px, gap 10, as the other rows. Selected: `surface-2` background, `accent` name, check icon.
- Name 13 px: the language name ("Arabic"), or the file name without extension when there is no language (ellipsis at the end). Detail (SDH, Forced, or the file name when two rows would read the same) in `muted` 12 px, right of the name, before the tag.
- **External tag:** 18 px tall, radius 5, padding 0 6 px, 1 px `border`, text "External" 10 px 600, letter-spacing 0.4 px, `muted`. On the selected row the tag border is `rgba(45,212,191,0.40)` and its text is `accent`. Right-aligned, 6 px left of the remove slot.
- **Remove slot:** 24×24 reserved at the right end of every external row (so nothing moves on hover); empty until the row is hovered, then a `x` icon 12 px in `muted` that turns `text` with a `rgba(255,255,255,0.10)` radius-6 wash on its own hover (100 ms, as buttons §11). Tooltip "Remove from this video". Pressed: scale 0.92, 80 ms.
- Hover (row): `surface-2`, 80 ms. Row tooltip after 600 ms: the full path, in the §3.1 tooltip style (`surface`, `border`, radius 8, 12 px 600, but path in 400, max width 420, ellipsis in the middle).
- **Missing file** (the saved file is gone): row at 45 % opacity, tag text "Missing" in `warn` with a `warn` border at 40 %, not selectable (no hover wash); the × still works.
- **Press:** the same as every menu item (no separate pressed look in §4); a click selects the track and closes the menu.
- **Long lists:** the menu shows at most 7 track rows (embedded + external + Off); more scroll inside the list part with a 4 px `track` scrollbar thumb on the right edge, 2 px from the edge, visible only while scrolling. The actions and footer stay fixed.
- **Empty state** (no embedded and no external subtitles): Off (checked) and one non-clickable 40 px line in `muted` 12 px, 12 px left padding: "No subtitles found next to this video", then the separator and the two actions. The CC button is therefore **enabled whenever a video is open** (it was disabled with no tracks, §3.2); without any subtitle on, it has no underline.
- **Keyboard:** the menu keeps today's behaviour (arrows move, Enter chooses, Esc closes); `Delete` on a highlighted external row = remove.

### 12.2 Adjust popup "SUBTITLE TIMING & SIZE" (decision: small popup, like the speed menu, plus keys with OSD)
Chosen over OSD-only because it gives mouse users a way to adjust, reset and pick an encoding, and shows the current values; the keys (§12.4) remain the fast path.
- Opened from the menu row "Adjust timing and size…". The subtitle menu closes (exit 100 ms) and the popup opens at the **same anchor** (above the CC button, right-aligned, 8 px gap) with the normal enter animation; Esc or a click outside closes it. While it is open the overlay never hides (counts as an open menu, §3.3) and the key shortcuts still work and update it.
- Look: `surface`, 1 px `border`, radius 14, padding 8, same shadow. Width **260**. Header "SUBTITLE TIMING & SIZE" (small caps §4).
- **Row Delay** (48 px, radius 10): label "Delay" 13 px `text` on the left, then a stepper aligned right: `[−]` value `[+]`.
- **Row Size** (48 px): label "Size", same stepper.
- **Stepper:** buttons 32×32, radius 8, icon `minus` / `plus` 14 px, 1.8 px stroke, `text`; hover `rgba(255,255,255,0.10)` 100 ms; press scale 0.92 80 ms; **disabled** (limit reached) 45 % opacity, no hover. Gap 4 between button and value. Value field 68 px wide, centred, 13 px 600, tabular numbers, `text`; in `accent` when it is not the default (0.0 s / 100 %). Hovering the value shows a `surface-2` wash (radius 8) and the tooltip "Click to reset"; click resets that one value.
- **Value texts:** delay `+0.3 s`, `0.0 s`, `−1.5 s` (U+2212); size `110 %`, `100 %`. Steps: delay ±0.1 s (Shift ±1.0 s with the keys; the buttons give ±0.1 s, Shift-click ±1.0 s), size ±10 %. Ranges: delay −300 s … +300 s, size 50 % … 300 %.
- **Back button** (added at the user's request 2026-12-08): a `‹` chevron (16 px, `muted`, `text` on hover) left of the header title, in a 24 px hover square (same hover/press motion as the steppers); the title moves right by 20 px. Click returns to the subtitle menu (§12.1) with CC still highlighted. Tooltip "Back to subtitles". Esc still closes everything.
- **Row Encoding** (48 px, shown only while an **external text** subtitle is the selected track, otherwise hidden): label "Encoding"; on the right a 32 px button with the current choice ("Auto", or "Windows-1256" …) in `muted` 13 px and a `›`. Opens a submenu (variant `submenu`, 300 px, §4.1) to the right of the popup: header "ENCODING", rows 32 px: Auto · UTF-8 · Arabic (Windows-1256) · Arabic (ISO-8859-6) · Western (Windows-1252) · Cyrillic (Windows-1251) · UTF-16 (Cyrillic added at the user's request 2026-12-08; the Auto detection order is unchanged); the current one has the check mark. Choosing re-reads the file; the OSD shows `Subtitle encoding: Arabic (Windows-1256)`.
- Separator (1 px `border`, margin 6 px 4 px), then the row **Reset delay and size** (40 px, 13 px `text`, `reset` icon 16 px `muted`); disabled (45 %) when both are at their defaults.
- Footer in `muted` 11 px: "Z / X delay · − / = size · Shift+Backspace reset".
- While the popup is visible the key actions do **not** show the OSD (the popup is the feedback); persistence is the same.
- Height: 8 header + 48 + 48 (+48) + separator + 40 + footer ≈ 230 px (278 with the Encoding row).

### 12.3 OSD texts (§5, top-left, 1.5 s, replaced in place when a key repeats)
| Action | Text |
|---|---|
| Delay later / earlier | `Subtitle delay +0.3 s` / `Subtitle delay −0.1 s` |
| Delay back to zero | `Subtitle delay 0.0 s` (via reset: `Subtitle delay and size reset`) |
| Size up / down | `Subtitle size 110 %` / `Subtitle size 90 %` |
| Limit reached | the same text with `· max` / `· min` added (`Subtitle size 300 % · max`, `Subtitle delay +300.0 s · max`) |
| Reset (Shift+Backspace or popup) | `Subtitle delay and size reset` |
| Track chosen (menu, `J`) | `Subtitles: Arabic — External` (embedded rows keep `Subtitles: Arabic`) |
| File added or dropped | `Subtitles loaded: <file name>` |
| Encoding changed | `Subtitle encoding: Arabic (Windows-1256)` |
| Files found, none chosen (no embedded tracks, several candidates) | `Subtitle files found: Arabic, English · J to choose` |
| Folder values applied at file open | `Subtitles · +0.3 s · 110 %` only when either is not default and no other folder OSD is shown; otherwise they join the existing `Folder settings applied` |
| Selected file missing after restart | `Subtitle file not found: <file name>` |
| Not readable | `Can't read subtitle file: <file name>` |
| Empty | `Subtitle file is empty: <file name>` |
| Not a subtitle | `Not a subtitle file: <file name>` |
| Too large | `Subtitle file is too large: <file name>` |
Subtitle OSD uses the same style as §5; file names are shortened in the middle past 40 characters. Notices on the player screen are OSD, not toasts (§6.1).

### 12.4 Keyboard shortcuts (physical keys, layout independent; rows for the README table)
| Key | Action |
|---|---|
| `Z` | Subtitle delay −0.1 s (earlier) |
| `X` | Subtitle delay +0.1 s (later) |
| `Shift+Z` / `Shift+X` | Subtitle delay −1.0 s / +1.0 s |
| `-` | Subtitle size −10 % |
| `=` | Subtitle size +10 % |
| `Shift+Backspace` | Reset subtitle delay and size |
Free in the current table (checked against README Shortcuts and `ui/keymap.py`). `-` and `=` are physical OEM keys (VK 0xBD, 0xBB) that must be added to the keymap table. Holding a key repeats at the system rate. They do nothing when no file is open. Prior art: mpv `z`/`x` ±0.1 s (and `Z`/`X`), VLC `G`/`H` ±50 ms.

### 12.5 Drop target hint
While a **subtitle file** is dragged over the player (a drag whose only items are `.srt .ass .ssa .vtt .sub`) and a video is open:
- A layer over the video (not over the header): `rgba(14,15,22,0.55)` background, radius 18 (the video's), with an inset 12 px **1.5 px dashed `accent`** border, radius 14.
- In the middle a pill (`surface`, 1 px `border`, radius 22, 44 px tall, padding 0 18): `upload` icon 18 px in `accent` + "Drop to load subtitles" 13 px 600 `text`; under it, `muted` 12 px: "for <video name>".
- Fades in 180 ms and out 180 ms (the dialog backdrop timing, §11); gone on drop, on leaving the window or on Esc.
- If the drag has a video or folder, the existing behaviour is unchanged (no hint). On the **start screen**, with only a subtitle file: the same dashed border on the drop zone and the text "Open a video first"; on drop the error toast (§6.1 style) shows "Open a video first, then drop the subtitle file".
- The drop-zone text on the start screen (§7) is unchanged.

### 12.6 Settings menu
*Forget settings for this folder* (§4.1) also clears the remembered subtitle delay and size and is enabled when only those are saved. Its OSD stays "Folder settings cleared". No other header menu changes. (A "Subtitles ›" item in Playback is a gap, below.)

### 12.7 Start-screen toast text
The only toast: "Open a video first, then drop the subtitle file" (warning icon in `warn`, text 13 px `text`, §6.1 shape).

### 12.8 Motion (§11, nothing new)
| What | Enter | Exit |
|---|---|---|
| Subtitle menu and the Adjust popup | the dropdown row of §11 (160 ms `enter`, 6 px / scale 0.96, bottom-right corner) | 100 ms `exit`; when one replaces the other the old one exits while the new one enters |
| Encoding submenu | the Submenu row (140 ms, translateX −8) | 100 ms |
| External row appears (a file was added while the menu is open) | opacity 0→1, 120 ms, ease-out | row removed: opacity 1→0 120 ms then the list closes the gap in 120 ms `enter` |
| Remove × appears on hover | opacity 100 ms | 100 ms |
| Stepper hover / press | Button hover and press rows (100 ms, scale 0.92 80 ms) | — |
| Value changes in the popup | the number cross-fades 80 ms (the row-hover duration); colour to `accent` 80 ms | — |
| Menu "Adjust" row value (`+0.3 s · 110 %`) | opacity 80 ms | — |
| Drop hint | opacity 180 ms (dialog backdrop row) | 180 ms |
| OSD text | drawn by mpv, no animation (as §5) | — |
No new curve is needed.

### 12.9 Gaps / needs your decision
1. Is the popup right, or do you want OSD-only (no popup; encoding via a right-click or a File menu item)?
2. CC button enabled with no subtitle tracks (changes §3.2: "disabled when the file has no subtitle tracks"). OK?
3. The `External` tag text and look (outlined tag, `muted`), or a different mark (a small file icon)?
4. Should the Playback menu get a "Subtitles ›" submenu (Add file…, Delay −/+, Size −/+, Reset), since the header menus list shortcuts? Proposed: not now.
5. Add "Open subtitle file…" to the File menu (§4.1)? Proposed: not now (menu row and drop only).
6. Keys `Z`/`X`, `-`/`=`, `Shift+Backspace` (§12.4): confirm, or give your own.
7. Menu list cap of 7 rows before scrolling; ok?
8. Errors as OSD only on the player screen (the spec's toast is start-screen only). Or extend toasts to the player?
9. The `Missing` tag and 45 % look for a vanished file.
10. Mockup of the OSD for subtitle delay/size uses the §5 style; no separate bubble like the ±5 s circles. OK?

### 12.10 Mockup checklist (for a future `design/mockups/subtitle-external.html`, one interactive page like `playlist-motion.html`)
- [ ] Subtitle menu: Off checked + embedded rows + external rows (one selected, one hovered with the × visible, one `Missing`), separator, the two action rows, footer.
- [ ] Same menu, an external row with long file name (ellipsis) and one with SDH detail.
- [ ] Same menu, empty state (only Off, the muted line, the actions).
- [ ] Same menu with 9 rows (scroll state, scrollbar thumb).
- [ ] "Adjust timing and size…" row with non-default value text in `accent`.
- [ ] Adjust popup: default values; non-default (accent values); a stepper at its limit (disabled); stepper hover and pressed; the Encoding row with its submenu open; the Reset row enabled and disabled.
- [ ] OSD lines: delay, size, limit, reset, "Subtitles: Arabic — External".
- [ ] Drop hint over the video (with a subtitle in the drag) and on the start screen.
- [ ] Start-screen toast "Open a video first, then drop the subtitle file".
- [ ] Arabic subtitle line (Noto Naskh Arabic 600) shown at 90 %, 100 %, 150 % so the size range reads.

## 13. (PROPOSED) Audio mode

**PROPOSED by Claude 2026-12-06, not approved; do not build the UI until the user approves.** The user delegated the design; every value uses the tokens (§2) and motion (§11). Anything new is marked **NEW**. Mockup: `design/mockups/audio-mode.html` (one page with a state switcher outside the window frame: ready, computing, no cover, long Arabic title, 640 px width).

Audio mode is the **stage** that replaces the black video surface: a title block (cover, title, artist · album) above a waveform that is the seek surface, with the elapsed/total times and a fixed control row directly under it. The header, the menus (§4), the OSD (§5) and every shortcut are unchanged.

**Changed at the user's request 2026-12-08: there is NO bottom overlay in audio mode** (no scrim, no timeline, no controls row). The waveform is the only seek surface; the controls live in the stage under the waveform and never auto-hide (13.15). Everything below that still mentions the overlay, the overlay timeline or "two timelines" was replaced or removed by this change; 13.15 is the authoritative description of the control row.

```
┌ stage (#000, radius 18) ───────────────────────────────────────────────┐
│ [OSD top-left]                   [2× ▸▸ top-centre]    [Audio][Playlist]│  top band 72 px
│  ┌────┐  Midnight Drive                                                 │
│  │cover│ Neon Harbour · After Hours                                     │  title block (13.4)
│  └────┘                                                                 │
│        ▏▎▍▋▌▊▉█▉▊▌▋▍▎▏▎▍▋▌▊▉█▉▊▌▋▍▎▏  waveform (13.3), playhead        │
│  0:15                                                            0:22   │  time row 13 px muted
│  [vol][━━]            [⟲5]  ( ▶ 72 )  [5⟳]            [1.5×][⚙]        │  control row (13.15)
│                                                                    [⛶]  │  fullscreen 40×40
└─────────────────────────────────────────────────────────────────────────┘
```

### 13.1 When it applies
- The file has at least one audio track and **no real video track**. An embedded cover picture (attached picture / `albumart` stream) is **not** video; it is used as the cover (13.4). Detection and peak computation are code, not UI.
- Anything else (any real video track) uses the normal video surface; no waveform.
- Changing files in a playlist (§9) between video and audio files switches the stage with the cross-fade of 13.12.
- Stage background: `#000`, the same as the video area (radius 18 in the window, 0 in fullscreen). No gradient, no blurred cover.

### 13.2 Layout (the stage lives inside the video area; all positions are relative to it)
| | 1280×800 window (area 1248×732) | 640×360 minimum (area 608×292, "compact") |
|---|---|---|
| Compact rule | area width ≥ 720 and height ≥ 480 | area width < 720 **or** height < 480 |
| Side margin (title block and waveform) | 64 px | 24 px |
| Title block top | 96 px (below the OSD band, 13.9) | 60 px |
| Waveform box width | area width − 2 × margin = 1120 px | 560 px |
| Waveform box height | `clamp(72, 30 % of area height, 220)` = 220 px | **changed 2026-12-08:** `clamp(48, 22 % of area height, 220)` = 64 px (was 87; the control row needs the room) |
| Waveform vertical position | **changed 2026-12-08:** the whole bottom stack (waveform + time row + control row, 13.15) is centred between the bottom of the title block and the bottom of the stage; see 13.15 for the numbers | same rule |
| Bars | 224 (1120 ÷ 5) | 112 |

- **Fullscreen:** no radius, no header; side margin `clamp(64, 6 % of width, 160)`, title block top `max(96, 10 % of height)`, waveform box height `clamp(72, 30 %, 320)` (**NEW**: the cap rises from 220 to 320 only in fullscreen). Bars stay 3 px with 2 px gaps; a wider screen shows more bars, never fatter ones. The control row, time row and fullscreen button follow 13.15 (same sizes, never scaled up).
- **Playlist panel open (§9.2):** the stage (title block, waveform, time row, control row) **shrinks** by the panel width (360 px) so the whole waveform stays visible and clickable, but only while the remaining stage width is ≥ **560 px** (**changed 2026-12-08** from 480: the control row needs 560 px, 13.15). Below that (for example the 640 px window) the panel overlaps the stage as in §9.2 and the stage keeps its full width underneath. Motion: 13.12. The compact rule above is evaluated on the stage's width (after the shrink), not the area's (**NEW**).
- Hit areas: the waveform hit box is the bars' x range plus half a gap on each side, and the box height plus 16 px above and below (so quiet, flat passages are still easy to hit).

### 13.3 Waveform drawing
| Item | Value |
|---|---|
| Data | about 2000 normalized max-amplitude peaks (0..1) for the whole file |
| Bar | width **3 px**, gap **2 px** (pitch 5 px), centred on the middle line, mirrored above and below, ends fully rounded (radius 1.5 px). The widths never change; only the number of bars does |
| Bar count | `N = floor((box width + 2) / 5)`, the row of bars centred in the box |
| Resampling | bar *i* takes the **max** of peaks `[i·2000/N, (i+1)·2000/N)`, then a gamma `value^0.8` so quiet passages stay visible. 2000 peaks always exceed N (N is at most a few hundred), so no interpolation is needed |
| Half height | `max(1.5 px, value × box height / 2)`: the quietest bar is a 3 px dot, the loudest fills the box |
| Played part | `accent` |
| Not played | `muted` at **40 %** opacity |
| Playhead edge | the colour change is a **pixel-exact clip** at the playhead x, not per bar: accent is drawn clipped to x ≤ playhead (the bar under the playhead is split). Over a 2-hour file one pixel is about 6.4 s, over a 20-second file about 0.02 s; it moves smoothly in both |
| Redraw | on resize (bars re-resampled to the new width), on a DPR change and on every frame while something animates. HiDPI: bars are 3 logical px; their x positions snap to whole device pixels |
| Long and short files | 2 h: 224 bars of about 32 s each; 20 s: 224 bars of about 0.09 s each. Same look rule |

Examples of the resample: 1120 px wide gives 224 bars (each bucket about 9 peaks); 560 px gives 112 bars (each about 18 peaks); a 2560 px wide fullscreen (margin 154, box 2252 px) gives 450 bars.

### 13.4 Title block (never hides)
| Part | Value |
|---|---|
| Cover | 96×96 px (compact 56×56), radius 14 (compact 10), 1 px `border`, aspect-fill square crop, decoded once per file at 2× the size for HiDPI |
| No cover | **a tile, not nothing**: the same box in `surface` with a 1 px `border` and a `music` (note) icon, 36 px (compact 24), 1.8 px stroke, `muted`. Decision: the layout and alignment of the block stay identical with and without cover, and the tile tells the user this is audio mode |
| Gap cover to text | 20 px (compact 14) |
| Title | Sora 600, 26/32 px (compact 16/22), `text`, one line, ellipsis at the end |
| Second line | artist · album, Sora 400, 15/20 px (compact 12/16), `muted`, one line, ellipsis. Order "artist · album" with the middle dot `·` surrounded by spaces |
| Text column | vertically centred against the cover; width = box width − cover − gap |
| Full text | tooltip after 600 ms (the §3.1 tooltip style, 400 weight, max width 420) with title and the second line |

- **Tags**: title = tag `title`; second line = tag `artist` (fall back to `album_artist`) and `album`, joined with ` · `; if only one exists, only it is shown, with no separator.
- **No tags**: title = **file name without extension**; no second line; the title is then centred against the cover.
- **No title tag but an artist**: title = file name without extension, second line as above.
- **Long title elision**: one line, ellipsis at the logical end. The window header (§3) keeps showing the file name and, in a playlist, "· 6 / 8".
- **Never hides** (decision): the block is part of the stage, not of the overlay. It is the only place the title appears while the overlay and cursor are hidden, so it must not disappear; it is also small, off-centre and has no hover state, so it does not need to hide for a "clean" look.

### 13.5 Bidi and Arabic titles
- Direction is decided **per block by the first strong character of the title** (Qt `Qt::LayoutDirectionAuto`, `QTextOption::setTextDirection`), not by the app (the UI is English).
- An **RTL title mirrors the block**: the cover moves to the **right** end of the margin box, the text column is **right-aligned**, and the second line follows the title's direction and alignment (one direction for the block, so both lines align on the same edge). Ellipsis is at the logical end, which is the left side. The waveform is **never mirrored**: time always runs left to right.
- Font: `Sora` first, with **Noto Naskh Arabic** (bundled, §2) as the fallback family so Arabic runs connect and shape; the title uses weight 600 and a size of **29 px** (compact 18) for Arabic-led titles (Naskh renders small next to Sora); the second line keeps 15 px.
- Mixed text (Latin words inside an Arabic title): the Unicode bidi algorithm decides; do not insert marks. Digits stay left-to-right inside the run.
- The mockup state "long Arabic title" shows the mirrored block.

### 13.6 Interaction (waveform)
| Event | Behaviour |
|---|---|
| Hover | cursor `PointingHandCursor`; the tooltip (13.7) shows the time under the pointer; the **hover highlight** lights the range between the playhead and the pointer. Unplayed bars in the range: `muted` at **75 %**. Played bars in the range (pointer behind the playhead): `accent` at **55 %** (a preview that they will become unplayed). The bar under the pointer: `text` at 92 %. Each bar's tint fades in and out in **100 ms** (the Button hover duration), so a fast sweep leaves a short trail |
| Click (press and release, under 3 px of movement) | seek to the time under the pointer (same seek call as the timeline), no OSD |
| Drag | press starts a scrub: cursor `SizeHorCursor` while dragging, the timeline's scrub rules (continuous seeks, throttled as the timeline does), pointer capture so the drag continues outside the box and clamps to the first and last bar, the tooltip follows the pointer, the played edge follows the pointer **instantly** (no 80 ms smoothing), the live pulse is paused (decays), and the elapsed label in the time row follows the pointer live. Release ends the scrub; nothing else happens (**changed 2026-12-08:** there is no overlay to force visible; the row "Press while the overlay is hidden" was removed) |
| Wheel, keys | unchanged (volume, Left/Right ±5 s, Shift ±30 s, and so on). The waveform takes no keyboard focus |
| Leave | the hover highlight and tooltip clear (100 ms) unless a drag is running |

**Click conflicts (decision).** The waveform hit box only seeks. Everywhere else on the stage (title block, cover, empty stage) the video-area conventions stay: single click = pause, hold the left button over 300 ms = 2× while held, and **double-click = fullscreen**. On the waveform, **double-click does not toggle fullscreen and a long press does not start the 2× hold**: both would fight with seeking (a double-click on a seek spot would also fullscreen; a long press is a scrub). A press on the waveform never pauses.

**One seek surface (changed at the user's request 2026-12-08, replaces the earlier "two timelines" decision).** The waveform is the only seek surface in audio mode; the overlay timeline no longer exists here. It keeps seeking while computing or failed (flat line, 13.10). The playhead marker (the pixel-exact accent/muted edge of 13.3; no separate line is added) and the hover time bubble (13.7) stay on the waveform.

### 13.7 Tooltip
The same component as §3.1: `surface`, 1 px `border`, radius 8, 12 px 600, tabular numbers, 26 px tall, padding 0 10, text "3:50" or "1:07:18". Position: centred on the pointer's x, clamped 8 px inside the stage, **8 px above the top of the waveform box** (not the bar, so it does not jump while moving). The time shown is the continuous time under the pointer, not snapped to a bar. Appears with opacity 100 ms and follows the pointer instantly (the timeline tooltip has no animation of its own).

### 13.8 Live pulse
**Changed at the user's request 2026-12-06: the source is LIVE loudness from mpv, not the cached peaks.** Bars near the playhead swell with the loudness of the audio that is playing now. The cached peaks still give the static waveform shape only.

| Item | Value |
|---|---|
| Source | an mpv audio filter `@lvl:lavfi=[astats=metadata=1:reset=1:measure_perchannel=none:measure_overall=RMS_level]`, read through the property `af-metadata/lvl` key `lavfi.astats.Overall.RMS_level` (dB). It is inserted **before** scaletempo2 (`af pre`): mpv logs an error and warns of desyncs when a `lavfi` filter sits after a speed-changing filter, and measuring the source level is independent of the speed anyway. It is added only in Audio mode, when the bars are ready, with animations on, the window not minimised and the file not ended; it is removed for any non-audio file, on stop and when those conditions end (a video file never has it) |
| Reading | polled on the Qt thread every **40 ms** (25 per second) by the engine (`PlayerEngine.start_level_meter()` / `stop_level_meter()`, signal `level(float)`), only while playing; paused: polling stops |
| dB to 0..1 | linear in dB from **-60 dB (0)** to **-10 dB (1)**; `-inf` and junk give 0 |
| Envelope | one-pole in time at the 60 fps frame rate: **attack 40 ms**, **release 300 ms** (tokens `AUDIO_PULSE_ATTACK_MS`, `AUDIO_PULSE_RELEASE_MS`); it also interpolates between the 25 Hz readings. No reading for 400 ms: the target falls to 0 and the pulse decays |
| Radius | **6 bars** each side of the playhead x (13 bars), centred on the playhead x |
| Falloff | `w(d) = 0.5 + 0.5·cos(π·d / 7)` for `d` in bars from the playhead, 0 outside the radius |
| Effect | bar half height × `(1 + 0.12 · L · w)`: **max scale 1.12** at the centre when `L` is 1, never wider (the 3 px rule), clamped inside the box; no colour change |
| Frame rate | drawn every frame (60 fps) on the shared motion driver; idle frames are skipped |
| Off | **paused** (decays over the release, then drawing stops and polling stops), while computing, after an error, at the end of the file (keep-open), during a drag, when the window is minimised, and when **Windows "Animation effects" is off** (no filter is installed then) |

### 13.9 Overlay, OSD and indicator positions
- **Changed at the user's request 2026-12-08:** the §3.3 overlay show/hide rules do **not apply** in audio mode: there is no overlay, so nothing auto-hides (title block, waveform, time row and control row are always visible). The scrim does not exist either.
- **Cursor (NEW, Claude's call):** it **stays visible** in audio mode; no idle hide. Everything on the stage is a live control that is always shown, so a vanishing cursor would only make the user hunt for it, and there is no clean-viewing benefit to protect (no picture). (§3.3 cursor hiding still applies to video files.)
- OSD (§5, top-left, 26 px from the left, 22 px from the top): **unchanged**; the OSD band is the top 72 px (compact: 56 px) of the stage; the title block starts at 96 px (compact 60 px), so **no collision**. There was never an OSD at the bottom, so removing the overlay moves nothing. The OSD text is drawn by mpv over the stage exactly as over video.
- Hold-to-2× indicator (§5, top-centre): **unchanged**, same band and same reason. The hold can only start outside the waveform and the control row (13.6, 13.15). No collision with the title block (left aligned, or right aligned in RTL, and lower).
- The ±5 s feedback bubbles of §11 are **not shown** in audio mode (NEW): the skip buttons are on screen and animate on press, and the "−5 s" OSD still shows.
- Subtitles: none (no video). **There is no CC button in audio mode** (changed 2026-12-08); the `J` key and the subtitle menu of the Playback/Settings flows stay as they are for keyboard users.
- Resume prompt (§6) and dialogs dim the stage as the video; the waveform is shown behind them (peaks are loaded before the prompt when cached).

### 13.10 States
| State | Look |
|---|---|
| **Computing** | all bars at minimum height (a flat 3 px line of dots at the bar pitch) in `track`, played part not coloured, no pulse. The waveform is already a seek surface (click and drag work, tooltip shows the time). No spinner, no text |
| **Ready** | bars grow in once (13.12), then the normal drawing. If the peaks come from the cache and are ready within 150 ms of opening, the flat line is skipped and the bars grow in directly |
| **Error** | peaks failed: the flat line stays (in `track`, still seekable) and the OSD shows **"Waveform unavailable"** once per file open (§5 style, 1.5 s). No retry UI |
| **Paused** | everything stays (nothing hides in audio mode); the Play/Pause button shows the play icon; pulse decays and stops |
| **Ended (keep-open)** | all bars `accent`, no pulse, elapsed = total, Play/Pause shows the play icon |
| **Speed not 1×** | the accent speed pill is shown left of the gear (13.15); at 1× it is hidden |
| **Speed menu open** | the §4 speed menu above the gear, the gear rotated 45° (13.15) |
| **Fullscreen** | 13.2 fullscreen rules + 13.15; the fullscreen button shows `minimize` |
| **Seeking (drag)** | 13.6 |
| **Hover** | 13.6 |
| **With / without cover** | 13.4 (art, or the music tile) |
| **With / without tags** | 13.4 |
| **Long title** | 13.4 ellipsis; tooltip with the full text |
| **Arabic title** | 13.5 mirrored block |
| **Minimum size 640×360** | compact column of 13.2 and the compact column of 13.15; the playlist panel overlaps (13.2) |
| **Window resize** | the stage re-lays out each frame (title block and box are simple), bars re-resample; no animation |

### 13.11 Keyboard and menus
Nothing new: Space, arrows, `F`, `M`, `A`, `L`, `I`, `]`/`[` and every header menu item behave as in the other sections; every button of 13.15 has the same shortcut as its player twin (same tooltips "Name (key)" above the button). No button takes keyboard focus. **Audio track** appears only with more than one audio track (§3.2); in audio mode it is a 40×40 button at the top-right of the stage (13.15). There is no setting to turn the waveform off in this version (gap 8).

### 13.12 Motion (§11 tokens; everything is painted, no `QGraphicsOpacityEffect`, no blur; every animation is interruptible from its current value)
| What | Enter | Exit |
|---|---|---|
| Stage in from the start screen | the §11 "Start screen ↔ player" row: cross-fade 200 ms, incoming scale 0.98→1, `enter` | the same row backwards |
| Cover + title block when a file opens | opacity 0→1 + translateY 8→0 px, 220 ms, `enter` (the Playlist panel opacity duration) | opacity 1→0, 100 ms, `exit` (when the next file replaces it) |
| Bars grow in (peaks ready) | each bar's half height from the minimum to its value, **300 ms** (the §11 start-screen slide duration), `enter`; **NEW stagger:** left to right, bar *i* starts `i / N × 300 ms` after the first, so the sweep takes at most 600 ms for any width. Colours are final from the first frame | on file change or error: all bars shrink to the flat line in 160 ms, `exit`, then the next file's state starts |
| Played edge | none: pixel-exact clip follows the position every frame; a seek jumps (as the timeline) | — |
| Hover highlight per bar | tint 100 ms (Button hover) | 100 ms |
| Tooltip | opacity 100 ms; position follows instantly | opacity 100 ms |
| Live pulse | smoothing of 13.8, not a transition | decays with the 220 ms release |
| Stage re-layout with the playlist panel | the title block's side margin animates **240 ms**, `enter` (the panel's translate); the **waveform fades out in 100 ms, re-flows to the new width while invisible, fades in in 160 ms `enter`** (re-flowing bar by bar every frame would make bars flicker) | the same, with the panel's 160 ms `exit` for the margin |
| Time row + control row when a file opens | fade and slide together with the cover + title block row above (opacity 0→1 + translateY 8→0, 220 ms, `enter`) | opacity 1→0, 100 ms, `exit` |
| Buttons (hover, press), Play ↔ Pause icon, gear rotation, speed pill, volume slider, menus, OSD | unchanged (§11); the pill uses the "Speed badge" row, the Play circle's hover is 13.15 | unchanged |
| Overlay show/hide | **not applicable in audio mode** (no overlay, changed 2026-12-08) | — |

**Reduced motion** (Windows "Animation effects" off, honored app-wide since 2026-12-06, see §11): the grow-in, the fades, the hover tints and the pulse are skipped (final state at once; no measuring filter).

### 13.13 Mockup
`design/mockups/audio-mode.html` (added to §8's list when this section is approved). Values in the page: waveform box 1120×220 at 1280×800; 3 px bars, 2 px gaps; played 38 %; hover on one bar with the tooltip; the pulse is previewed with a simulated beat added to the envelope (the real source is 13.8). The switcher is a review aid and is not part of the app. Updated 2026-12-08 for 13.15: states `#ready` (default), `#computing` / `#flat`, `#nocover`, `#arabic`, `#narrow` (640×360), `#fullscreen` (1920×1080, no header, no radius) and `#speed` (pill at 1.5× with the speed menu open and the gear rotated). Renders: `design/renders_sora/audio-mode-<state>.png` (script `scripts/render_mockups_sora.py`).

### 13.14 Gaps / needs your decision
1. **Double-click and long-press on the waveform** do nothing special (they only seek/scrub), so fullscreen and 2× hold work on the rest of the stage. You asked that the waveform "also responds" to those; I chose not to because a double-click would seek twice and fullscreen. Recommendation: keep it as designed.
2. **Pulse on long files.** Resolved by the user 2026-12-06: the pulse uses live loudness (13.8), so it is a real beat on files of any length.
3. **Playlist panel shrinks the stage** (≥ 480 px left) instead of overlapping. Recommendation: shrink, as designed; the cost is the 100/160 ms waveform fade when the panel opens or closes.
4. **No-cover tile** (music icon) rather than no box. Recommendation: tile, so the block's layout never changes.
5. **Resolved by the user 2026-12-08:** no overlay in audio mode; the waveform is the only seek surface and the controls sit under it (13.15). The earlier "two timelines" proposal is withdrawn.
6. **Reduced motion:** decided by the user 2026-12-06: the Windows animation setting applies app-wide (§11).
7. **New values:** the grow-in stagger (300 ms spread, bar 300 ms), the fullscreen box cap 320 px, the 6-bar pulse radius and the 1.12 max scale. Recommendation: accept; they are all in one table (13.3, 13.8, 13.12).
8. **No setting to hide the waveform** (everything is automatic). Recommendation: none until someone asks.
9. **Stage background** pure `#000` like the video. Alternative: `bg`. Recommendation: `#000` (no seam at the rounded corners and the same as video).
10. **Title can use two lines** on wide windows? Designed as one line with ellipsis plus a tooltip. Recommendation: one line.

### 13.15 Control row under the waveform (changed at the user's request 2026-12-08; replaces the overlay)

Items marked **NEW** are Claude's call (the user left them open). Every colour is a §2 token, every motion a §11 token.

**Stack (all inside the stage; x relative to the stage).**

| Part | Regular (stage ≥ 720 wide and area ≥ 480 tall) | Compact (13.2 rule) | Fullscreen |
|---|---|---|---|
| Waveform box | 13.2 / 13.3 | 13.2 (64 px tall) | 13.2 (cap 320) |
| Time row | 16 px tall line, **8 px** below the waveform box (NEW) | 6 px below | as regular |
| Control row | **72 px** tall, **20 px** below the time row (NEW) | **56 px** tall, 10 px below | as regular |
| Stack height | 220 + 8 + 16 + 20 + 72 = 336 | 64 + 6 + 16 + 10 + 56 = 152 | `wave + 116` |
| Vertical placement (NEW) | the whole stack is centred in the free band between the title block's bottom and the stage's bottom: equal space above and below (1280×800: 102 px each; 640×360: 12 px each). If the band is too small the waveform box shrinks (never below 72, compact 48) so each side keeps at least 24 px (compact 10 px) | same | same |

- **Time row:** elapsed on the left, total on the right, Sora 400 13 px, `muted`, tabular numbers, aligned to the first bar's left edge and the last bar's right edge. Format as the player's time label ("0:15", "1:07:18"). Elapsed is also the **click target of the remaining-time toggle**: clicking it shows "-0:07" (the same toggle the player's time label has, one shared state, session only; NEW: consistency with the player). Padding 4 px around the label for the hit area, `PointingHandCursor`, no hover background. While scrubbing it follows the pointer.
- **Control row** is a **3-column grid** `1fr auto 1fr`, so the centre group stays exactly on the stage's centre line whatever the side columns hold. Horizontal extent = the waveform box width, but never closer than **64 px** to the stage's left/right edge (compact: **54 px**) so the side columns never touch the fullscreen button (NEW). It never auto-hides and takes no focus. Always LTR.

| Part | Regular | Compact (NEW scale-down) |
|---|---|---|
| **Back 5 s / Forward 5 s** (centre) | 52×52, icon 30 px (the "5" at 10 px 600), `text` | 44×44, icon 26 (the "5" at 9 px) |
| **Play/Pause** (centre) | **72 px circle**, `accent`, icon 30 px filled in `on-accent` | 56 px circle, icon 26 |
| Gap in the centre group | **24 px** | 16 px |
| **Volume** (left column, left-aligned) | button 48×48, icon 22 px, then the §11 hover slider (hidden, 160 ms to 64 px, `track` filled `text`, 3 px tall) opening to its right | button 40×40, icon 20, slider 48 px |
| **Gear** (right column, right-aligned) | 48×48, icon 22 px, rotates 45° while its menu is open (§11) | 40×40, icon 20 |
| **Speed pill** (left of the gear, 2 px gap) | height 26, padding 0 10, radius 13, `accent` background, `on-accent` text, Sora **13 px 600**, tabular numbers ("1.5×", "0.75×"); hit height 32 px | same, height 24, padding 0 8 |
| **Fullscreen** | 40×40 at the stage's bottom-right corner, 16 px from the right and bottom edges, icon 20 px `text`, `maximize` / `minimize` | 40×40, 6 px from the edges |
| **Audio track** (only with more than one audio track) and **Playlist** (only in a playlist) | 40×40 buttons at the stage's **top-right**, 12 px from the edges, Playlist rightmost, Audio track to its left, 8 px gap; same icons and tooltips as §3.2 / §9.1; the Playlist button has the §9.1 active background while the panel is open (NEW, the old right group has no room now) | same, 8 px from the edges |
| **Previous / Next** (only in a playlist, §9.1) | 44×44, icon 22, one on each side of the centre group, 12 px from the skip buttons (NEW); Previous disabled on the first file, Next on the last | 40×40, icon 20, 8 px |
| CC | **not shown** in audio mode | not shown |

- **Hover and press** = the §11 button rows: hover background `rgba(255,255,255,0.10)` in 100 ms, press scale 1→0.92 in 80 ms. The Play circle has no visible white tint on `accent`, so its hover is `accent` → `#5EEAD4` (the link-hover tint the mockups already use) in 100 ms (NEW); press scale as the others. The pill hovers the same way as the Play circle. Play ↔ Pause icon cross-fade: §11. Muted shows `volume-x`.
- **Speed pill at 1× (NEW):** **hidden.** It shows only when the speed is not 1×, exactly like the §3.2 badge, so a normal file keeps a clean row and the pill always means "this is not normal speed". It sits out of the flow (positioned left of the gear), so the gear never moves when it appears (§11 "Speed badge" spring: opacity 120 ms + scale 0.6→1 200 ms) or changes text. The pill and the gear both open the **same** speed menu.
- **What the gear opens (NEW, consistency):** the **same speed menu as the player** (§4, 190 px wide; the player's ⚙ opens only the speed menu, there is no other settings popup). Placement as §4: above the button, right-aligned to the gear, 8 px gap, §11 menu motion scaling from its bottom-right corner. The menu is kept 8 px inside the stage; when the stage is too short for it (640×360), it keeps the §4 look and scrolls inside (max height = stage height − 16 px). Esc or a click outside closes it.
- **Click conflicts:** the row and the time labels only do their own thing: a click is not a pause, a long press is not the 2× hold, a double-click is not fullscreen. The empty stage keeps the video-area conventions (13.6).
- **Playlist panel (§9.2):** while the panel shrinks the stage (stage ≥ 560 px, 13.2) the grid reflows with the stage width (the centre group stays on the stage's own centre line, the side columns stay at the stage's edges). Below 560 px the panel overlaps and the stage does not move. With the panel docked, its bottom edge stops 64 px above the stage bottom in audio mode so the fullscreen button stays reachable (§9.2's "84 px above the controls" is replaced by this, NEW).
- **Columns never collapse:** the minimum stage is 560 px (13.2), and at 560 px the compact row is 452 px wide with a 272 px centre group (with a playlist, 176 px without), leaving at least 88 px per side column, which fits the volume button + 48 px slider and the gear + pill. Nothing else shrinks below the compact sizes.
- **Arabic / RTL:** the control row, time row and waveform **do not mirror** (media controls stay LTR: elapsed left, total right, Back left of Play, volume left, gear right). Only the title block mirrors (13.5). Numerals in the time row are Latin digits.
- **OSD and the 2× indicator:** top-left and top-centre, unchanged (13.9). No cursor idle-hide (13.9).
- **Keyboard focus:** none, as the player's buttons.
11. **Audio-mode control layout (user change 2026-12-08)** and its NEW sub-decisions (13.15): hidden pill at 1×, cursor never hides, remaining-time toggle on the elapsed label, gear = the player's speed menu, compact scale-down, top-right Audio/Playlist buttons, playlist panel stops 64 px above the bottom. Recommendation: accept.
