# 7enaish: External subtitles (Step 2, item 2) — Design

*Date: 2026-12-06 · Status: **PROPOSED by Claude, not approved** · Extends `2026-12-04-media-player-design.md` §2 (Subtitles) and §3 (non-goals: "external subtitle files, subtitle size and timing")*
*UI details live in `2026-12-04-7enaish-ui-spec.md` §12 (also proposed). Nothing here may be built until Mohamed approves; items marked **[Proposal]** are the author's choices for him to confirm or change. The questions only he can answer are at the end.*

## 1. Intent and why
Downloaded courses and films often come without embedded subtitles, or with subtitles that are slightly out of sync, too small, or garbled because they were saved in an old Arabic code page. Today 7enaish can only use tracks inside the file. This step lets him use `.srt`/`.ass` files that sit next to the video (or that he drops on the player), pick the right one fast, fix the timing with a key press, make the text bigger, and have the player remember all of it for the course folder, the same way it already remembers speed, audio and subtitle language.

**Success:** an `.srt` in Arabic, whatever its encoding, shows connected and right-to-left; a course folder with `lesson1.mkv + lesson1.ar.srt ...` plays with Arabic subtitles on every lesson with no clicks after the first; one key press moves the timing by 0.1 s; a size and delay that fixed one lesson are already applied to the next.

## 2. Goals
- Find subtitle files automatically (sidecar files, `Subs\` folders) and offer them in the existing subtitle menu next to the embedded tracks.
- Load a file manually (**Add subtitle file…**, native dialog) or by drag and drop on the player.
- Correct encoding for UTF-8 (with or without BOM), UTF-16, Windows-1256, ISO-8859-6 and Windows-1252, with a way out when detection is wrong.
- Remember the chosen external file per video, and apply the folder language preference to external files too.
- Subtitle **delay** (±0.1 s steps) and **size** (10 % steps) by key and by a small popup; remembered per folder.
- Everything works in a folder playlist: every file finds its own sidecar.

## 3. Non-goals (this step)
- Searching or downloading subtitles online (design §3: no online features).
- Editing, converting, or saving subtitle files; burning them in (that is Edit mode, Step 3).
- Bitmap subtitle files beyond what mpv does on its own (`.sub`+`.idx` VobSub and `.sup` are opened if mpv can, but get no special UI).
- Per-line styling controls (font, colour, outline). Only size and delay.
- A second (dual) subtitle track.
- Auto-matching subtitle files with a *different* base name (for example episode 2's subtitle for episode 3's video).

## 4. Anti-goals (failures even if it "works")
- A subtitle of the **wrong episode** or wrong language appearing by itself.
- Arabic text that is **disconnected, reversed or shown as mojibake** (`ÇáÓáÇã`) with no way to fix it.
- A delay or size set for one file silently leaking onto another file or folder it does not belong to.
- A removed or moved subtitle file crashing the open, or leaving the player on a dead track.
- Touching, renaming or writing next to the user's video or subtitle files. (Reading only. Any re-encoded copy lives in memory or `%APPDATA%\7enaish\`, never beside the video.)
- Breaking existing behaviour: embedded tracks, `J`/`V`, per-file and per-folder memory, the overlay-aware margin.

## 5. Constraints
- Same stack: mpv decodes, parses and renders subtitles (libass); no second subtitle renderer in Python.
- Shortcuts must stay layout independent (`hplayer/ui/keymap.py` matches physical keys by Windows virtual-key code). Z and X are already in its A–Z table; `-` and `=` (VK 0xBD / 0xBB) need adding.
- The engine contract (`EngineProtocol`) is "ask before changing"; new engine methods are therefore listed in §12 for the lead to approve.
- UI follows the spec; the on-player message channel is the mpv OSD (spec §6.1: toasts exist only on the start screen).
- Storage: the SQLite `Store`; new tables must be created if missing so old databases migrate (as `playlists` and `folder_settings` did). Adding columns to `folder_settings` needs an explicit `ALTER TABLE` when the column is missing, because `CREATE TABLE IF NOT EXISTS` does not add columns.

## 6. Current state the design builds on (read from the code)
- Subtitle menu: `open_overlay_menu("cc")` in `main_window.py` builds "Off" + one row per `Track` (`track_labels.sub_parts` gives name + muted detail), footer `J next track · V show/hide`. Menu variant `track` is 260 px wide, rows 40 px.
- `Track(id, lang, title, codec, channels, default, forced)`: no field says "external". `types.py` is owned by the lead.
- `cycle_sub` goes track 1 … last, then Off, then track 1.
- Per file (`files` table: `sub_id`, `SUB_OFF` sentinel): the choice including Off. Per folder (`folder_settings.sub_pref`, `TrackPref(lang, title, off)`): language (+ title) or Off, matched by `match_pref`; a file's own choice wins; no match keeps the file default.
- mpv options in `engine/player.py`: `sub_font="Noto Naskh Arabic"`, `sub_fonts_dir`, `sub_margin_y=22`. The margin follows the overlay through `core/sub_layout.sub_margin(visible, video_h)` (22 units hidden; `round(100*720/h)` when the controls show). mpv's own defaults are otherwise untouched (`sub-auto` is therefore at mpv's default, which already loads exact-name sidecars by itself: see §8.2).
- Drop: `dropEvent` sends every dropped path to `controller.open_paths`, which ignores non-media files; native dialog helper: `open_dialog.choose_files`.

## 7. Approaches considered

### 7.1 Who finds and loads the files
| Approach | Trade-off | |
|---|---|---|
| **A. Leave it to mpv** (`sub-auto=fuzzy`, `sub-file-paths=Subs:Subtitles`) | Almost no code. But mpv decides what is loaded and selected; fuzzy matching loads other episodes' subtitles (anti-goal); the app cannot show a clean list, remember choices by path, or treat language tags; track ids are unknown until playback starts. | Rejected |
| **B. App finds files with a pure function, mpv only renders** (`sub-auto=no`; app calls `sub-add`) | Full control, testable without mpv, per-file memory by path, clean menu, exact matching rules. Needs a small engine addition and a scan on open. | **Recommended** |
| C. App re-encodes every file to UTF-8 and always feeds mpv a temp copy | Perfect encoding control, but writes temp files, loses ASS fonts/relative paths, extra moving parts. | Rejected (kept only as a fallback for a stubborn encoding, see §9) |

### 7.2 Subtitle size
| Approach | Trade-off | |
|---|---|---|
| **A. `sub-scale` with `sub-ass-override=scale`** | One number. Plain text (`.srt`, `.vtt`) grows. ASS files keep their own colours, fonts, positions and effects, and also scale. Typeset signs scale with it (accepted). | **Recommended** |
| B. `sub-scale` only (mpv default override) | Does not enlarge ASS files that set their own size: the size keys appear to do nothing on `.ass`. Surprising. | Rejected |
| C. `sub-ass-override=force` | Everything obeys our font/size, so size works the same everywhere, but destroys the file's styling and positions (karaoke, signs, coloured speakers). | Rejected as default; could be a future toggle |
| D. Change `sub-font-size` | Only affects plain text; same gap as B. | Rejected |

Also keep mpv's `sub-scale-with-window=yes` (default), so size is relative to the window and fullscreen looks the same as windowed. The builder must check, with the bundled libmpv, that `sub-scale` really moves ASS text when `sub-ass-override=scale`; if it does not, fall back to C for ASS only **[builder to verify]**.

### 7.3 Delay and size adjustment UI
| Approach | Trade-off | |
|---|---|---|
| OSD only (keys) | Zero UI, matches the player's style, but no way to type a precise value, no reset button for mouse users, no discoverability. | Not enough alone |
| **Keys + OSD, plus a small popup opened from the subtitle menu** | Keys for speed, popup for discoverability, mouse use and the encoding picker. Reuses the speed-menu look. One more popup to build. | **Recommended** |
| Popup only | Slow during playback; keys are what he will actually use. | Rejected |

### 7.4 Where delay and size are remembered
| Scope | Fits | Problem |
|---|---|---|
| Global | Size (it is about eyes and screen) | A delay for one release wrongly applies to everything |
| Per file | Delay of a single movie | A course of 40 lessons with the same offset means 40 corrections |
| **Per folder, with a per-file override for delay** | The course use case (the reason folder settings exist); same "file's own wins, then folder" rule as audio/subtitle choice | Two levels to explain |

## 8. Decisions

### 8.1 Finding files **[Proposal]**
Pure function `find_sidecars(video_path, listdir) -> list[Candidate]` in a new `hplayer/core/sub_files.py` (no Qt, no mpv, no disk access except through the injected `listdir`; case-insensitive on Windows).

- **Where we look** (never recursive beyond this): (1) the video's own folder; (2) `Subs`, `Sub`, `Subtitles`, `Subtitle` folders next to the video (case-insensitive); (3) one level below those, a folder named like the video stem (`Subs\<video stem>\*`), the common layout of release packs.
- **Extensions:** `srt, ass, ssa, vtt, sub` (also `idx` as the entry of a VobSub pair: if `name.idx` exists, `name.sub` is not listed separately).
- **What matches** (stem = video file name without extension, compared case-insensitively):
  1. `<stem>.<ext>`: exact match, no language.
  2. `<stem>.<tag>[.<tag>…].<ext>` where tags are, in any order: a language code (2- or 3-letter, using the same table as `core/tracks.py`: `ar`, `ara`, `en`, `eng` …, plus the words `arabic`, `english` …) and the flags `forced`, `sdh`, `hi`, `cc`, `default`. Examples: `name.ar.srt`, `name.en.sdh.srt`, `name.ara.forced.srt`. A tag that is neither (for example `name.v2.srt`) still matches, shown by its tag text.
  3. Inside `Subs\<stem>\` (rule 3 above) **every** subtitle file is a candidate, since the folder is already named after this video; language comes from the file name (`2_English.srt`, `Arabic.srt`, `ara.srt`).
  4. In `Subs\` itself (not in a stem-named folder) only files following rules 1 and 2.
- **Never matched:** a file whose stem is not the video's stem plus a dot (so `lesson10.ar.srt` is not offered for `lesson1.mkv`; the dot rule matters). This is the anti-goal guard. The only way to use such a file is the manual **Add subtitle file…** or drag and drop.
- **Limits:** at most 24 candidates; each file must be 1 byte to 10 MB (see §8.11).
- **Order of candidates** (also the order in the menu): language name A–Z, but the user's preferred languages first (Arabic, then English; open question 3), then non-forced before forced, then file name in natural order.
- **Label:** language name (`track_labels.language_name`) + detail from the flags (`SDH`, `Forced`); no language: the file name without the video stem (`Subs\2_English.srt` yields language English). Two candidates with the same label get the file name as detail so they can be told apart.

### 8.2 What is loaded and what is only offered **[Proposal]**
All candidates are **listed** in the subtitle menu. Candidates are not loaded into mpv until used (lazy `sub-add`), so a folder with 20 variants costs nothing, and mpv's track list stays clean. **Selected automatically** (first rule that applies; steps 1 and 2 are the existing rules, unchanged):
1. The file's own saved choice (external file or Off).
2. The folder preference (language/Off), now matched against embedded **and** external candidates (see §8.6).
3. If neither exists and the video has **embedded subtitle tracks**: the embedded default stays (today's behaviour). Candidates are only listed.
4. If neither exists and there are **no embedded tracks**: exactly one candidate (or exactly one in a preferred language) is selected automatically; otherwise nothing is selected and the OSD says `Subtitle files found: Arabic, English · J to choose` once.
5. `forced`-flagged candidates are never auto-selected by step 4 (they usually hold only foreign-speech lines).
mpv's own sidecar loading is turned **off** (`sub-auto=no`), otherwise mpv would add the exact-name file a second time and might select it before our rules run. **[builder to verify the default of the bundled libmpv]**

### 8.3 Manual add and drag and drop **[Proposal]**
- **Add subtitle file…** (row in the subtitle menu): native dialog like Open (`choose_files`-style helper with a subtitle filter: `Subtitles (*.srt *.ass *.ssa *.vtt *.sub)` and `All files`), starting in the video's folder (or its `Subs` folder if that exists), single selection. The file is added, selected, remembered for this video (§8.5) and shown as an `External` row.
- **Drop** of one or more `.srt/.ass/.ssa/.vtt/.sub` files on the player while a video is open: load the **first** file for the current video, select it, add the others to the menu (not selected). With a drop that mixes a video (or folder) with subtitle files, the video wins and the subtitle files are ignored (the sidecar scan finds them if they belong). On the **start screen** a subtitle-only drop does nothing but show the toast `Open a video first, then drop the subtitle file`.
- Only for the **current file**; the playlist's other files are not affected (they find their own sidecars).
- The extension check is case-insensitive; the content check of §8.11 applies equally.

### 8.4 Encoding **[Proposal]**
- Reading is done with mpv's decoder through the global option `sub-codepage`, set by the app **before** each `sub-add` (it is a global option, so it is set per load). The app does **not** rely on mpv's `auto` alone, because without the optional `uchardet` library in the bundled build mpv only knows UTF-8 plus one fallback, and a wrong guess shows mojibake silently.
- A pure function `detect_encoding(data: bytes, lang_hint: str | None) -> EncodingGuess(name, confident)` in `core/sub_files.py` reads the first 64 KB:
  1. BOM: UTF-8 BOM → `utf-8`; FF FE / FE FF → `utf-16`.
  2. No BOM but alternating NUL bytes → `utf-16le`/`be`.
  3. Strictly valid UTF-8 → `utf-8` (also plain ASCII).
  4. Otherwise a legacy code page. With a language hint of Arabic/Persian/Urdu (from the file name tag or the folder preference) or when decoding as `cp1256` gives mostly Arabic letters (more than about 60 % of the non-ASCII letters, with ا and ل frequent): `cp1256`. A second candidate `iso-8859-6` is scored the same way and wins only if it scores clearly higher. Else `cp1252`.
  The result is passed as `sub-codepage=<name>` (for `utf-8` use `utf-8:cp1256`-style fallbacks only if the builder finds mpv fails on a valid UTF-8 file; keep it explicit otherwise).
- **When detection is wrong:** the adjust popup has an **Encoding** row (default `Auto`) listing `UTF-8`, `Arabic (Windows-1256)`, `Arabic (ISO-8859-6)`, `Western (Windows-1252)`, `UTF-16`. Choosing one re-adds that file (remove + `sub-add`, keeping the current position) and remembers the encoding for that file path. **Documented fallback** if the picker is cut from the first build: on a load whose result still looks wrong, the user can re-add the same file after converting it to UTF-8 in any text editor; the app never rewrites the file.
- ASS/SSA files carry their own `[Script Info]` text but are read with the same codepage option; it is harmless for UTF-8 files.
- **Verification (must be tested, §11):** the same Arabic sentence stored as UTF-8, UTF-8 BOM, UTF-16 LE with BOM, Windows-1256 and ISO-8859-6 must all render identically: letters connected, right-to-left, no Latin mojibake. Mixed lines (Arabic with an English word and digits) are checked by eye.

### 8.5 How external tracks appear in the subtitle menu **[Proposal]**
Order: **Off**, embedded tracks (file order, unchanged), then external files (order of §8.1, manual/dropped files after the detected ones in the order added), then a separator, then the actions **Add subtitle file…** and **Adjust timing and size…**, then the footer line. Each external row shows the label of §8.1 and a small **External** tag on the right in place of today's detail text (the SDH/Forced detail moves left of the tag). A row for a file that has vanished is greyed with the tag `Missing`. Hover on an external row shows `×` (remove from this video). Exact sizes: UI spec §12.2 (that spec section is also proposed).
- **J** cycles in the same order (embedded, then external, then Off). It cycles over **loaded or loadable** rows; reaching a not-yet-loaded external row loads it (lazy add).
- **Remove (×):** removes the row for this video only: a manual/dropped file is forgotten; a detected sidecar is **hidden for this video** (remembered, so it does not reappear). It never deletes the file. If the removed row was selected, the player falls back through the normal rules (§8.2) without showing the removed file again. Hidden entries are restored by *Settings > Forget settings for this folder* only for the files of that folder; **[open question 6]**.
- The CC button is enabled whenever a video is open (it was disabled with no tracks), so that **Add subtitle file…** is reachable; with no tracks it shows only Off and the actions.

### 8.6 Memory **[Proposal]**
- **Per file** (new table `file_subs`, created if missing; keyed like `files` by the video's path, size and mtime so a replaced video forgets it, the same purge rule as resume): `choice_path` (the selected external file, absolute path, or NULL), `choice_enc` (encoding override or NULL), `added` (JSON list of manually added/dropped files), `hidden` (JSON list of hidden detected files), `delay_ms` (integer, NULL = inherit). Selecting an embedded track or Off clears `choice_path`; the existing `files.sub_id` keeps meaning "embedded choice or Off". Precedence at open: `choice_path` (if the file still exists) > `sub_id` > folder preference > default.
- **If the file is gone:** a missing selected file is skipped silently except one OSD `Subtitle file not found: <name>` when it was the explicit choice; the player then applies the normal rules. A missing manual entry stays in `added` (so a USB drive that comes back works) but shows as `Missing` and is not selectable. Detected files are re-scanned at every open, so they simply vanish from the list.
- **Per folder** (`folder_settings`): new nullable columns `sub_delay_ms` and `sub_scale` (see 8.8). The existing `sub_pref` (`TrackPref(lang, title, off)`) is reused: choosing an external track with a language saves `TrackPref(lang, title)` exactly as for embedded tracks. An external track with **no** language and no title is not remembered at folder level (the existing rule: nothing to match on); its per-file choice still is.
- **Matching:** `match_pref` is called on the combined list (embedded + detected external). **A language match on an embedded track beats an external one** (the file's own subtitles are in sync by construction); among externals the §8.1 order applies. So a course folder with `lesson1.ar.srt…` and a saved Arabic preference selects each lesson's own Arabic sidecar. Both embedded and external "Arabic" in one file selects the embedded one; the user can pick the external one, and that per-file choice wins from then on.
- **What "Off" means:** unchanged: no subtitle shown. Off as a per-file choice or a folder preference suppresses auto-selection and the "files found" OSD hint. Hidden-by-`V` (`sub-visibility` off) does not unload anything; both external and embedded subtitles reappear on `V`. Off never deletes added files from the list.
- **Forget:** *Forget settings for this folder* also clears the folder's `sub_delay_ms` and `sub_scale` (and enables itself when only those are saved). Per-file external choices are **not** cleared by it (they belong to the file, not the folder), the same as per-file embedded choices today.

### 8.7 Playlists and auto-advance **[Proposal]**
Nothing is carried over from the previous file except what the existing folder rules carry. On each file open: scan sidecars for **that** file, apply §8.2, apply that file's delay (own, else folder, else 0) and size (folder, else global default, else 100 %). `sub-delay` and `sub-scale` are mpv properties that survive a file change, so they must be **written explicitly on every open**, otherwise lesson 1's offset leaks into lesson 2 (anti-goal). The same applies after "Reopen with software decoding".

### 8.8 Delay and size **[Proposal]**
- **Delay:** step **0.1 s**, coarse step (with Shift) **1.0 s**, range **−300 s … +300 s**, stored as integer milliseconds (no float drift), shown with one decimal and sign (`+0.3 s`, `0.0 s`, `−1.5 s`, with the real minus sign U+2212 as in the existing OSD). Positive = subtitles appear **later** (mpv `sub-delay`). It applies to whatever subtitle is shown, embedded or external.
- **Size:** step **10 %**, range **50 % … 300 %**, default 100 %, stored as an integer percent and applied as `sub-scale = pct / 100`, with `sub-ass-override=scale` (§7.2). Shown as `110 %`.
- **Pure functions** (`core/sub_adjust.py`, no Qt): `step_delay(ms, direction, coarse) -> ms`, `step_scale(pct, direction) -> pct`, `format_delay`, `format_scale`, clamp at the limits; the OSD/popup disable the step at the limit (no wrap).
- **Scope** (same ladder as audio and subtitle choice): **delay** = per file if set, else the folder's, else 0; **size** = the folder's, else the global default (setting `sub_scale`, default 100). A user change **saves to the folder** (the same target-folder rules as speed, README "Folder settings") and, for delay, also to the file. Reasoning: sync errors are about one release but courses are usually one release, so the folder carries it to the next lesson while a lone file still keeps its own value; size is about the viewer, so it follows the folder and falls back to one global default instead of resetting per course. **[open question 2]**
- **Reset:** `Shift+Backspace` sets both to 0 s / 100 % and **clears the saved values** at file and folder level (so a reset is stored, not just shown). The popup has the same resets, one per value and one for both.
- **Persist timing:** the engine value changes immediately; the Store write is debounced about 400 ms after the last key press (holding a key must not write 30 rows per second).
- **OSD while a size/delay key repeats** is replaced in place (mpv `show-text` replaces the previous text), never stacked.

### 8.9 Position, ASS and the overlay **[Proposal]**
- Keep the overlay-aware `sub_margin` rule untouched: it drives `sub-margin-y`, which positions **plain-text** subtitles (`.srt`, `.vtt`, and ASS lines the file does not position itself).
- **ASS/SSA with their own positioning** (`\pos`, `\an`, own `MarginV`) keep it. They may sit under the controls while the overlay is visible; the overlay hides after 2.5 s of inactivity, so this is accepted. We do not set `sub-ass-force-margins`. If it annoys him, the follow-up is `sub-ass-force-margins=yes` for ASS dialogue lines, noted as an option, not built. **[open question 5]**
- `sub-use-margins` stays at its default.
- Subtitle font: `sub-font="Noto Naskh Arabic"` is mpv's default for lines without their own font. ASS files that name a font use it when installed; otherwise libass falls back (Arabic glyphs still render through system fallback fonts). Our bundled font dir is already `sub_fonts_dir`. Fonts attached inside an MKV keep working for embedded ASS only.

### 8.10 Shortcuts **[Proposal]**
Checked against the table in the README (used: Space, F, arrows, M, `[` `]`, Backspace, `.` `,`, A, J, V, I, N, P, L, Home, Esc, Ctrl+O, Ctrl+Shift+O). Free and proposed:

| Key (physical) | Action | Prior art |
|---|---|---|
| `Z` | Subtitle delay −0.1 s (subtitles earlier) | mpv: `z` = −0.1 s |
| `X` | Subtitle delay +0.1 s (subtitles later) | mpv: `x` = +0.1 s; VLC: `H` later / `G` earlier (−/+50 ms) |
| `Shift+Z` / `Shift+X` | Delay −1.0 s / +1.0 s | (ours; mirrors Shift+arrows = bigger jump) |
| `-` | Subtitle size −10 % | none in mpv/VLC by default |
| `=` (the key with `+`) | Subtitle size +10 % | none |
| `Shift+Backspace` | Reset subtitle delay and size | mirrors `Backspace` = normal speed |

mpv's own `Z`/`X` (capital) are also ±0.1 s delay, which is why `Shift+Z/X` is a natural place for the coarse step; VLC's `G`/`H` are not used because they would need explaining next to `J`/`V` and were rejected for Arabic users who press `H` with their layout by habit (it is layout independent anyway: the physical key matters). `Z` and `X` share the keyboard row with `C`, free for later. The keys work while the subtitle popup is open and update it. No new key for "Add subtitle file…" (menu row only); `Ctrl+Shift+S` is left free on purpose for screenshot (Step 2).

### 8.11 Errors **[Proposal]** (texts: UI spec §12.7)
| Case | Behaviour |
|---|---|
| File cannot be read (permissions, locked, vanished during open) | Not added. OSD `Can't read subtitle file: <name>` |
| File is 0 bytes or has no recognisable cues | Not added. OSD `Subtitle file is empty: <name>` |
| Not a subtitle (binary, wrong content, an image renamed `.srt`) | Not added. OSD `Not a subtitle file: <name>` |
| Larger than 10 MB | Not added. OSD `Subtitle file is too large: <name>` |
| Loaded but mpv shows nothing (all cues before/after the video) | No error is detectable; the user sees nothing and can use delay or pick another file. Documented, not handled |
| Selected sidecar missing after restart | §8.6: skipped, OSD `Subtitle file not found: <name>` once |
| mpv rejects `sub-add` | Same as "cannot be read" |
| Drop with only unsupported files | Existing behaviour (ignored; OSD `No videos or audio files found` on the start screen only) |

The sniff in the first four rows is a pure function `sniff_subtitle(data, ext) -> Ok | Empty | NotSubtitle` (looks for `-->` for srt/vtt/`WEBVTT`, `[Script Info]`/`[Events]`/`Dialogue:` for ass/ssa, `{n}{n}` or `[n][n]` for MicroDVD, reads UTF-16 correctly, and treats NUL bytes in non-UTF-16 text as binary). On the player screen all of these use the **OSD** (spec §6.1 reserves toasts for the start screen); only the "Open a video first" message uses the toast.

## 9. Interplay with existing behaviour
- Embedded tracks, `J`/`V`, resume, per-file `sub_id`: unchanged; external is an addition in the same list.
- Folder preference saved from an external track: it is language-based, so it later also matches embedded tracks of the same language (same rule as today).
- Software-decoding reopen: the external choice, delay and size are re-applied after the reload (they are applied on every open, §8.7).
- The window title, the playlist panel and the resume prompt do not change.
- If detection and the picker both fail for a file, option C of §7.1 (app-side re-encode to an in-memory/`%APPDATA%` UTF-8 copy) is the documented escape hatch for a later release.

## 10. Performance
Sidecar scan: one `listdir` of the video folder and (if present) the `Subs` folders, done once per file open, off the UI thread is not necessary (a few ms), but it must never block on a dead network path: cap at 24 candidates and do the scan after the file has loaded (it does not delay playback start). Reading for detection: first 64 KB only. Sniff: first 64 KB. The 10 MB cap protects libass from pathological files. Lazy `sub-add` means at most the files the user actually selects are parsed. Adjustment keys call one property set; no re-parse (changing `sub-scale`/`sub-delay` is cheap); changing the encoding re-adds that one file only.

## 11. Testing approach
- **Pure, no window, no mpv** (`tests/test_sub_files.py`, `tests/test_sub_adjust.py`): `find_sidecars` on fake directory listings (exact name, `name.ar.srt`, `name.ara.forced.srt`, `lesson10.ar.srt` not matching `lesson1`, `Subs\` and `Subs\<stem>\`, case differences, `.sub`+`.idx`, the 24 cap, order); label function; `detect_encoding` on bytes generated in the test from one Arabic sentence encoded as UTF-8, UTF-8-BOM, UTF-16 (BOM and none), cp1256, iso-8859-6, cp1252 (Latin text); `sniff_subtitle`; `step_delay`/`step_scale` (limits, no drift over 1000 steps, formatting incl. U+2212); `match_pref` over embedded + external combined; store round-trip and migration of an old database (no `file_subs` table, no new `folder_settings` columns).
- **Controller with the fake engine** (`tests/fakes.py`): precedence of choice (file path > `sub_id` > folder pref > default), missing file, playlist hop writes delay/size on every open (no leak), Forget clears delay/size, `V` and Off.
- **Headless real mpv** (like `test_engine_media.py` / `scripts/verify_integration.py`): generate with ffmpeg a 5-second test clip and write `.srt` files in Arabic (UTF-8, BOM, UTF-16, cp1256) and English; load each with `sub-add` + the chosen `sub-codepage`; assert the track appears with the right id/title, `sub-delay` and `sub-scale` take effect, and grab a frame at a cue time (`screenshot-to-file`) to check text pixels exist in the lower area and that the **cp1256 and UTF-8 renders are pixel-identical**. Connected/RTL is confirmed by one **human check** on a fixed frame (looking at it), because connectedness is not machine-checkable cheaply; the test keeps that frame as a reference image so regressions are visible.
- **UI** (`tests/test_ui_*`): the subtitle menu rows (order, External tag, Missing, ×, footer), the popup rows and limits, keys through `keymap` with synthetic virtual-key codes (Z, X, `-`, `=`, Shift+Backspace), drop of a `.srt` on the player vs on the start screen.
- **By hand, once, on Mohamed's PC:** a real Arabic movie `.srt` saved from a download site (most are cp1256), an ASS fansub with positioned signs, a course folder of 3 lessons with `name.ar.srt`.

## 12. Left to the builder
- Module layout (suggested: `core/sub_files.py`, `core/sub_adjust.py`, controller methods `add_subtitle_file(path)`, `adjust_sub_delay(direction, coarse)`, `adjust_sub_scale(direction)`, `reset_sub_adjust()`, `set_sub_encoding(name)`), and the exact SQL for the migration.
- Engine additions (ask the lead; `protocol.py` is frozen): `add_external_sub(path, codepage, title, lang) -> int | None` (returns the new sid), `remove_sub(sid)`, `set_sub_delay(ms)`, `set_sub_scale(pct)`, plus the option changes `sub_auto="no"`, `sub_ass_override="scale"` at start-up. Today `Track` has no external flag; the controller can keep its own `dict[sid -> Candidate]` instead of changing `types.py`, or the lead can add `external: bool = False`.
- How the engine assigns track titles so `J` and the menu can map a sid back to a file.
- Exact mpv behaviour to verify with the bundled libmpv: the default of `sub-auto`; whether `sub-codepage` takes effect on a re-`sub-add` of the same path (if it caches, use `sub-reload` or remove first); `sub-scale` on ASS under `sub-ass-override=scale`; UTF-16 without BOM.
- Pixel values, durations and colours are not left open: they come from the UI spec §12.

## 13. Noted for later
Online search, a second subtitle track, subtitle font/colour options, `sub-ass-force-margins` toggle, a "sync to next/previous line" key (mpv `sub-seek`), per-language auto-selection settings screen.

## 14. Open questions for the user (most important first)
1. **Wrong-name files:** when there is only one video and one subtitle file in a folder but their names differ (for example `Lesson 1.mkv` and `lesson_one.srt`), should the player offer it? **Recommended: no.** It could pick the wrong episode; use *Add subtitle file…* or drop it. (The cost: you add it by hand once for each odd-named file.)
2. **Where delay and size are remembered:** per folder (with a per-file override for delay) as proposed, or per file only, or global only? **Recommended: size per folder with one global fallback; delay per file first, then the folder.** This makes a whole course follow one correction.
3. **What gets selected automatically** when a video has no embedded subtitles and several files are next to it. **Recommended:** pick Arabic if exactly one Arabic file exists, else show the OSD hint `Subtitle files found: Arabic, English · J to choose` and stay Off. If the video **has** embedded subtitles, keep its own default and only list the external ones.
4. **Keys:** `Z`/`X` for delay (±0.1 s, Shift ±1 s), `-`/`=` for size, `Shift+Backspace` to reset. OK, or different keys? **Recommended: as proposed** (mpv's `z`/`x` convention).
5. **ASS subtitles with their own position:** keep the file's positioning (may sit under the controls while they are visible) or force them above the controls like plain subtitles? **Recommended: keep the file's own position**; revisit only if it bothers you.
6. **Remove (×) on a detected file:** hide it for this video for good (as proposed) and let *Forget settings for this folder* bring them back? Or just hide until the next time the video opens? **Recommended: hide for this video, restore only through Forget.**
7. **Size range and step:** 50 %–300 % in 10 % steps, default 100 %. Is that right for your screen, or do you want larger text by default (for example 120 %)? **Recommended: keep 100 % default; one press of `=` twice gives 120 %, and the folder remembers it.**
8. **Drop with both a video and a subtitle file:** the video wins and the subtitle is found by the normal sidecar rules, or should a dropped subtitle always load for the video being opened? **Recommended: the video wins; a subtitle file dropped alone (while a video is open) is always loaded.**
