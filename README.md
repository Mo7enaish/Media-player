# 7enaish Player

Made by Henaish. Personal Windows media player: Python, PySide6 and libmpv. Controls are drawn over the video; resume where you stopped.

## Run from source
```
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
```
Put `libmpv-2.dll` in `vendor\` (not in git: extract it from the `mpv-dev-x86_64-*.7z` release of shinchiro/mpv-winbuild-cmake on GitHub with 7-Zip). Then:
```
.venv\Scripts\python main.py [video file]
```
Data (resume positions, recent list, settings) lives in `%APPDATA%\7enaish\7enaish.db`.
Test media: `.venv\Scripts\python scripts\make_test_media.py` (needs ffmpeg).

## Tests
```
.venv\Scripts\python -m pytest -p no:faulthandler
.venv\Scripts\python scripts\verify_integration.py     # real mpv: all test media, resume, kill, errors
```

## Build the exe
```
.venv\Scripts\pyinstaller hplayer.spec --noconfirm
```
Result: `dist\7enaishPlayer\7enaishPlayer.exe` (one folder; keep the folder together). The exe carries the Windows version info (ProductName "7enaish Player", CompanyName "Henaish", version from `hplayer.__version__`, written to `packaging\version_info.txt` by `scripts\make_version_info.py` at every build). Smoke test:
`7enaishPlayer.exe <file> --selftest <outdir> --selftest-secs 4` writes `selftest.png` and `selftest.json` and exits. Unknown `--flags` are ignored; the argument after an unknown flag is opened only if it exists on disk (Qt flags such as `-platform <name>` / `--style <name>` swallow their value).

The app icon (accent "7" on the dark rounded square) lives in `hplayer/assets/icons/app/`; regenerate it with `.venv\Scripts\python scripts\make_icon.py` (needs Pillow for the .ico).

### Installer (Inno Setup 6)
```
.venv\Scripts\python scripts\make_iss_extensions.py
ISCC.exe installer\7enaishPlayer.iss
```
Writes `dist\installer\7enaishPlayer-Setup.exe` (per-user, no admin, Start Menu shortcut, optional desktop icon, "Open with" registrations like the PowerShell script, folder context entry). `make_iss_extensions.py` generates `installer\generated.iss` (version and file types) from `hplayer.__version__` and `hplayer/core/media_ext.py`. The uninstaller keeps `%APPDATA%\7enaish` (your data) and removes the old "7enaish" registrations too.

## Install for your user (search, Open with, folders)
Per-user only (no admin): writes to your `HKCU` registry and your own Start Menu. Run from the project folder, after building the exe. Preview first (`-DryRun` lists every action and changes nothing), then install:
```
powershell -ExecutionPolicy Bypass -File scripts\install_7enaishPlayer.ps1 -DryRun
powershell -ExecutionPolicy Bypass -File scripts\install_7enaishPlayer.ps1
```
This adds a Start Menu shortcut (so Win key + `7enaish` finds it), registers 7enaish Player in "Open with" for all supported media types with the app icon, lists it in Settings > Apps > Default apps, and adds "Open with 7enaish Player" to the folder right-click menu. Re-run it after every rebuild (it is idempotent). It first removes the old "7enaish" registrations (Start Menu `7enaish.lnk`, `Applications\7enaish.exe`, ProgID `7enaish.Media`, folder entry) so "Open with" does not list two entries; you may need to pick the default app again once. Use `-ExePath <path>` for an exe elsewhere (default `dist\7enaishPlayer\7enaishPlayer.exe`).

It does not take over default associations (Windows protects them): choose 7enaish Player as default yourself in Settings > Apps > Default apps. If an old icon stays cached, sign out/in or restart explorer.

Remove (only what the installer created, plus the legacy "7enaish" entries; `%APPDATA%\7enaish` user data is kept unless you add `-RemoveUserData`, which asks to confirm):
```
powershell -ExecutionPolicy Bypass -File scripts\uninstall_7enaishPlayer.ps1 -DryRun
powershell -ExecutionPolicy Bypass -File scripts\uninstall_7enaishPlayer.ps1
```

## External subtitles
Sidecar files (same name, or in Subs / Subtitles folders) are listed in the CC menu as External; drop a .srt/.ass/.ssa/.vtt/.sub on the window or use File > Open subtitle file. Arabic Windows-1256, UTF-8 and UTF-16 files are detected automatically (a UTF-8 copy is made in the cache; your files are never changed). Delay and size are remembered per file and per folder (Forget clears them).

## Shortcuts
| Key | Action |
|---|---|
| Space / click | Play / pause, instantly on the press; a flash icon shows the new state in the video centre (not in audio mode; user request 2026-12-08) |
| Hold Space / hold left click (over 0.3 s) | Playing at 2x while held (temporary; user request 2026-12-06); release restores the speed, never toggles; a persistent "2x >>" mark shows top-centre until release |
| Double-click, F | Fullscreen (Esc leaves); a double-click leaves play / pause as it was |
| Left / Right | -5 s / +5 s |
| Shift+Left / Shift+Right | -30 s / +30 s |
| Control-bar skip buttons | -5 s / +5 s |
| Up / Down | Volume +5 / -5 |
| M | Mute |
| ] / [ | Faster / slower (0.25x to 4x) |
| Backspace | Normal speed |
| . / , | Next / previous frame |
| A | Next audio track |
| J | Next subtitle track (then Off) |
| V | Show / hide subtitles |
| Z / X | Subtitle delay -0.1 s / +0.1 s (Shift: 1 s) |
| - / = | Subtitle size -10 % / +10 % (50 to 300 %) |
| Shift+Backspace | Reset subtitle delay and size |
| I | Info (decoder, codec, dropped frames) |
| Ctrl+O | Open file |
| N / P | Next / previous file of a folder playlist |
| Home | Start the current file over (0:00) |
| Esc | Close menu / leave fullscreen |
| Up / Down, Home / End, Enter / Space, Delete | In an open menu: move the highlight, jump to the first / last row, choose the row, remove the highlighted external subtitle |

Drag a video (or a folder) onto the window to open it; `main.py <folder>` opens a folder as a playlist. Settings > Force software decoding; Playback > Reopen with software decoding.

## Playlist
UI (spec 9, 10): Previous / Next / Playlist buttons in the controls row (playlist mode only), playlist panel (`L`; Esc or the x closes it; clicking a row plays it; the overlay never hides while it is open), folder card in Continue watching (shares the 4-card cap, newest first; files inside a listed folder are not shown separately), `Ctrl+Shift+O` opens a folder (plain folder picker). Not yet in the File / Playback menus (spec 4.1 does not list them). Code: `hplayer/ui/playlist_panel.py`, `control_bar.py`, `start_screen.py`. Captures: `scripts/capture_playlist.py`. Hooks:

**Controller** (`hplayer/controller/playback.py`, `PlaybackController`)
- `open_paths(paths)`: the one entry point for the Open dialog (Ctrl+O / File > Open... / Open file button: native multi-select
  file dialog with our icon; Ctrl+Shift+O = native folder picker), drops and command-line paths (`main.py a.mp4 "D:\Show" ...`). One file -> `open`,
  one folder -> `open_folder`, otherwise an ad-hoc playlist: items in Explorer order by full path, folders expanded in place,
  loose files in one root section (title None). Missing paths and non-media files are ignored; ad-hoc playlists have no
  folder card (`pl.folder is None`, `pl.name == "Selection"`), per-file resume still works.
  Nothing playable -> `playlist_empty` -> "No videos or audio files found" (toast / OSD).
  Media = `hplayer.core.media_ext.MEDIA_EXTS` (`VIDEO_EXTS` + `AUDIO_EXTS`; audio plays with an empty video surface).
- `open_folder(path)`: media in the folder and its DIRECT subfolders only (one level; deeper folders are ignored;
  sections: root files, then each subfolder that holds media), Explorer order
  (`StrCmpLogicalW`). Starts at the first unfinished file (all finished -> first) with the normal resume prompt.
  Missing path -> `missing_file`; no media -> `playlist_empty(folder_name)`.
- `next()`, `previous()`, `jump_to(index)`: play another item; silent resume ("Resumed from m:ss - Home = start over" OSD),
  no prompt. No-op past either end. `restart_from_zero()` = Home.
- End of file auto-advances (silent resume); after the last file -> start screen (`stop()`, playlist cleared).
  Stop / fatal error also leave playlist mode. `open(path)` (single file) leaves it too.
- `playlist` (read-only `Playlist` or `None`), `playlist_index` (flat index, -1 = none).
- Signals: `playlist_changed(object)` (Playlist | None), `playlist_index_changed(int)`, `playlist_empty(str)`.
  Window title: `"<file> (i/n) — 7enaish Player"` via `title_changed`.

**Model** (`hplayer/core/playlist.py`): `Playlist.sections` -> `Section(title, items)` (`title` = relative folder path, `None` for root files),
`PlaylistItem(path, name)`; `len(pl)`, `pl.items`, `pl.item(i)`, `pl.locate(i) -> (section, item)`,
`pl.flat_index(section, item)`, `pl.index_of(path)`, `pl.folder`, `pl.name`. `scan_folder(path)` builds it.

**Store** (`hplayer/core/store.py`, table `playlists`, created on open so old DBs migrate): `PlaylistEntry(folder, last_path,
last_watched, total, finished)`; `put_playlist`, `get_playlist(folder)`, `recent_playlists(limit)`, `remove_playlist(folder)`.
The controller writes it on every file hop, when a file finishes, and on stop/shutdown. Independent of the file Recent list.

## Folder settings
A course folder remembers the playback **speed**, the **audio** preference and the **subtitle** preference (a language, with its title when it has one, or Off). Code: `hplayer/core/folder_settings.py` (ancestor walk, track matching), table `folder_settings` in `hplayer/core/store.py` (created if missing, so old DBs migrate; `FolderSettings`, `TrackPref`, `get_folder_settings`, `put_folder_settings`, `delete_folder_settings`).
- **Which folder.** A folder playlist saves on the folder you opened (its subfolder sections share it, so speed carries across sections and restarts). A single file opened directly (Open, Recent, cards) uses the nearest ancestor folder that has saved settings (walking up to the drive root, 32 levels at most); saving there updates that ancestor, or the file's own folder when no ancestor has any. Hand-picked multi-file / multi-folder playlists (`pl.folder is None`) neither save nor apply.
- **When it saves.** On a user change of speed, audio track, subtitle track (including Off, and `V` hiding subtitles). A change only touches its own field; the others stay.
- **When it applies.** At file open. The folder speed replaces the session carry-over (only when the folder has a speed; otherwise the old carry-over stays). A file's own saved audio / subtitle choice still wins; otherwise the track with the same language (and the same title if the preference has one and it exists; else the default one) is chosen; no match leaves the file's default; Off turns subtitles off.
- **OSD.** Once per file, when something was applied: `Speed 1.5× · folder`, or `Folder settings applied` if only audio / subtitles were. Nothing at 1× with nothing else applied. It appears when playback starts (after the resume prompt).
- **Settings > Forget settings for this folder** (after a separator): enabled while a saved setting applies to the open file / playlist; deletes it, shows `Folder settings cleared`, playback unchanged.
- **Controller API** (additive): `folder_settings_for(path) -> FolderSettings | None`, `forget_folder_settings()`, `has_folder_settings`, signal `folder_settings_changed(bool)`.
- Tests: `tests/test_folder_settings.py`, plus Settings-menu tests in `tests/test_ui_phase4b.py`; real-engine check in `scripts/verify_integration.py`.

After every rebuild run `.venv\Scripts\python scripts\smoke_exe.py` (Unicode-path smoke test of `dist\7enaishPlayer\7enaishPlayer.exe`: Arabic folder/file, title, playing, fonts; `--source` tests `python main.py` instead; PASS/FAIL, exit code 0/1).

HiDPI: video is rendered at widget size x device pixel ratio (sharp on a 200 % laptop screen and on a 100 % monitor, also when the window is dragged between them). `.venv\Scripts\python scripts\check_hidpi.py` checks it on every connected screen.

## Audio mode

UI built (spec 13): `hplayer/ui/audio_stage.py` (stage, title block, `WaveformWidget`), `hplayer/ui/audio_layout.py` (pure layout / device-pixel bar maths), wired in `MainWindow` (`waveforms=` service, built in `main.build()`); captures `scripts/capture_audio_mode.py`, tests `tests/test_audio_stage.py`. Audio mode = the file has audio and no real video track; embedded cover art does not count.

- **Detection**: `PlaybackController.audio_mode` (bool), `.media_info` (`{'audio_only','title','artist','album','has_cover'}`) and the signal `audio_mode_changed(bool, dict)`, emitted after `loaded`; it goes `False` on stop / new file / video file. The engine side is the additive `EngineProtocol.media_info()` (pure logic: `hplayer.core.waveform.is_audio_only(track_list)`).
- **Peaks**: `hplayer.engine.waveform.WaveformService(paths.waveforms_dir())`: `request(path) -> path_key`, then `ready(path_key, peaks)` / `failed(path_key, reason)`. `peaks` = 2000 linear 0..1 values (scaled by the file's max, floor 0.02 so silence stays flat; fewer for files under ~4 s). Draw with `core.waveform.display_curve(peaks)` (sqrt). Only the latest request is delivered; `cancel()` on close. `cached(path)` peeks the disk cache. Decoding uses PyAV (no ffmpeg exe needed), streaming, on one worker thread (2 h file ~ 11 s); peaks are of the default audio track and are not recomputed when the audio track is switched. `HPLAYER_WAVEFORMS=off` disables it (tests).
- **Cache**: `%APPDATA%\7enaish\waveforms\*.wf` (header + uint16 per peak), keyed by path+size+mtime, old versions deleted, 200 files max. Covers: `request_cover(path)` -> `cover_ready(path_key, bytes)` (PNG/JPEG, `QImage.fromData`), cached in `%APPDATA%\7enaish\covers\`.
- **UI maths** (`hplayer.core.waveform`): `x_to_time` / `time_to_x(.., width, duration, margin)`, `bars_for_width(width, peaks, bar_w=3, gap=2)` (max-pooling; pass device pixels on HiDPI), `level_at(peaks, position, duration, LevelState(), attack=, release=)` for the live pulse.
- **Live pulse (changed at the user's request 2026-12-06)**: the pulse is NOT derived from the peaks. `EngineProtocol.start_level_meter()` / `stop_level_meter()` add / remove the mpv audio filter `@lvl:lavfi=[astats=...]` (inserted BEFORE scaletempo2, `af pre`: mpv logs an error for a lavfi filter after a speed-changing one) and `PlayerEngine` polls `af-metadata/lvl` (`lavfi.astats.Overall.RMS_level`) every 40 ms on the Qt thread, emitting `level(float)` 0..1 (`core.waveform.db_to_level`: -60 dB to -10 dB). `WaveformWidget.on_level` feeds `core.waveform.LevelEnvelope` (attack 40 ms / release 300 ms, 60 fps). The filter exists only in Audio mode with the bars ready, animations on, window not minimised, file not ended; `level_at` stays for shape-only maths. `scripts/stress_level_meter.py` measures CPU and hunts crashes.
- **Animations**: Windows "Animation effects" off makes every animation instant app-wide (`ui/motion.py`; `tests/test_motion_off.py`).
- Test files: `scripts/make_test_media.py` writes `test_media/audio/` (mp3 / flac / m4a / mkv with and without cover, Arabic tags).

## Licence

7enaish Player is free software, licensed under the [GNU General Public License v3.0](LICENSE).
© Henaish. It bundles third-party software under its own licences; see
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
