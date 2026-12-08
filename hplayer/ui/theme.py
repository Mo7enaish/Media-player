"""Design tokens. UI spec section 2 plus the named extras of the plan ("Values the mockups add").

Every colour, size and radius used by the UI comes from here. Nothing else defines styling.
"""
from __future__ import annotations

from PySide6.QtGui import QColor

# ---- UI spec section 2 -------------------------------------------------------
BG = QColor("#0E0F16")
SURFACE = QColor("#191B25")
SURFACE_2 = QColor("#22253A")
BORDER = QColor("#262939")
TRACK = QColor("#2C2F42")
TEXT = QColor("#EEF0F6")
MUTED = QColor("#9A9FB2")
ACCENT = QColor("#2DD4BF")
ON_ACCENT = QColor("#0E0F16")
WARN = QColor("#F2A65A")
SCRIM_TOP = QColor(0, 0, 0, 0)
SCRIM_BOTTOM = QColor(0, 0, 0, round(0.72 * 255))

# ---- named extras (plan) -----------------------------------------------------
RECENT_HEADING = QColor("#C9CCD8")          # 15 px 600
RECENT_ROW = QColor("#14151E")
THUMB_PROGRESS_TRACK = QColor(255, 255, 255, round(0.18 * 255))
DIALOG_PROGRESS_TRACK = QColor("#2A2D40")
HOVER_FILL = QColor(238, 240, 246, round(0.35 * 255))
BTN_ACTIVE_BG = QColor(255, 255, 255, round(0.12 * 255))
DROP_BORDER = QColor("#2C2F42")
VIDEO_BG = QColor("#000000")                # mockup: video box background

# ---- radii (spec section 2) -------------------------------------------------
RADIUS_BUTTON = 10
RADIUS_MENU = 14
RADIUS_DIALOG = 20
RADIUS_VIDEO = 18
RADIUS_CARD = 14

# ---- fonts (px) --------------------------------------------------------------
FONT_FAMILY = "Sora"
SUB_FONT_FAMILY = "Noto Naskh Arabic"

# ---- window / header (plan: header 52, padding 0 24, gap 20) ------------------
HEADER_H = 52
HEADER_PAD_X = 24
HEADER_GAP = 20
LOGO_PX = 15
NAV_H = 32
NAV_PAD_X = 12
NAV_RADIUS = 16
NAV_GAP = 2
NAV_PX = 13
VIDEO_MARGIN_X = 16
VIDEO_MARGIN_BOTTOM = 16

# ---- overlay (spec 3, 3.1, 3.2) ---------------------------------------------
SCRIM_H = 48
TIMELINE_H = 14           # hit area
CONTROLS_H = 56
CONTROLS_PAD_X = 12
BTN = 44
BTN_GAP = 2
TL_INSET = 16
TL_TRACK_TOP = 6
TL_TRACK_H = 3
TL_TRACK_H_HOVER = 5
TL_KNOB = 12
TL_KNOB_HOVER = 14
TL_TIP_H = 26
TL_TIP_PAD_X = 10
TL_TIP_GAP = 18
TL_TIP_RADIUS = 8
TL_TIP_PX = 12
VOL_SLIDER_W = 64
VOL_SLIDER_H = 3
VOL_SLIDER_MARGIN_R = 10
TIME_PX = 13
ICON_PLAY = 24
ICON_SEEK = 26
ICON_VOLUME = 21
ICON_CC = 22
ICON_SETTINGS = 21
ICON_FULLSCREEN = 21
ICON_AUDIO = 21
SEEK_LABEL_PX = 9
SEEK_LABEL_TOP = 17
SKIP_BUTTON_S = 5                      # control-bar skip buttons (back / forward), seconds; user request 2026-12-06
BADGE_H = 15
BADGE_TOP = 4
BADGE_RIGHT = 1
BADGE_PAD_X = 4
BADGE_RADIUS = 4
BADGE_PX = 9
CC_UL_BOTTOM = 6
CC_UL_INSET = 13
CC_UL_H = 2

# ---- popup menus (spec 4, 4.1; plan) ----------------------------------------
MENU_BOTTOM_GAP = 80      # plan: menu bottom sits 80 px above the video bottom
MENU_BORDER = 1
MENU_SHADOW_BLUR = 48
MENU_SHADOW_DY = 18
MENU_SHADOW_ALPHA = 0.5
MENU_HEADER_PX = 11
MENU_HEADER_SPACING = 0.8
MENU_ITEM_PX = 13
MENU_SHORTCUT_PX = 12
MENU_FOOTER_PX = 11
MENU_HEADER_LINE = 14     # line box of the 11 px header/footer text (measured from the renders)

# variant -> metrics (speed / track from the mockups; header / submenu from spec 4.1)
MENU_METRICS = {
    "speed": dict(width=190, pad=6, item_h=32, gap=0, pad_x=10, radius=8, check=15, check_gap=8,
                  head_l=10, head_t=8, head_b=6),
    "track": dict(width=260, pad=8, item_h=40, gap=2, pad_x=12, radius=10, check=16, check_gap=10,
                  head_l=12, head_t=8, head_b=6),
    "header": dict(width=240, pad=6, item_h=32, gap=0, pad_x=12, radius=8, check=16, check_gap=10,
                   head_l=12, head_t=8, head_b=6),
    "submenu": dict(width=300, pad=6, item_h=32, gap=0, pad_x=12, radius=8, check=16, check_gap=10,
                    head_l=12, head_t=8, head_b=6),
}
MENU_SEP_MARGIN_Y_TRACK = 6
MENU_SEP_MARGIN_X_TRACK = 4
MENU_SEP_MARGIN_Y_HEADER = 4
MENU_SEP_MARGIN_X_HEADER = 6
MENU_FOOTER_PAD = (12, 4, 6)   # left, top, bottom
MENU_SUBMENU_GAP = 4

# ---- external subtitles (UI spec 12) ----------------------------------------------------------
MENU_ROWS_MAX = 7                                  # 12.1: track rows (Off + embedded + external) before the list scrolls
TAG_H = 18                                         # "External" / "Missing" tag
TAG_RADIUS = 5
TAG_PAD_X = 6
TAG_PX = 10
TAG_SPACING = 0.4
TAG_GAP = 6                                        # tag -> remove slot
TAG_ACCENT_BORDER = QColor(45, 212, 191, round(0.40 * 255))
TAG_WARN_BORDER = QColor(242, 166, 90, round(0.40 * 255))
REMOVE_SLOT = 24
REMOVE_ICON = 12
REMOVE_RADIUS = 6
REMOVE_HOVER_BG = QColor(255, 255, 255, round(0.10 * 255))
SCROLL_W = 4
SCROLL_EDGE = 2
NOTE_PX = 12
NOTE_PAD_X = 12
ACTION_VALUE_PX = 12
ADJ_ROW_H = 48
ADJ_STEP_BTN = 32
ADJ_STEP_RADIUS = 8
ADJ_STEP_ICON = 14
ADJ_STEP_GAP = 4
ADJ_VALUE_W = 68
ADJ_VALUE_PX = 13
ADJ_FOOT_PX = 11
ADJ_TIP_CLICK_RESET = "Click to reset"
MOTION_REMOVE_MS = 100                             # remove x fades in / out
MOTION_VALUE_MS = 80                               # value cross-fade in the Adjust popup / menu row value
MOTION_SCROLLBAR_MS = 900                          # scrollbar thumb: visible while scrolling, then fades
MOTION_DROPHINT_MS = 180                           # 12.5, the dialog backdrop timing
DROP_HINT_BG = QColor(14, 15, 22, round(0.55 * 255))
DROP_HINT_INSET = 12
DROP_HINT_BORDER_W = 1.5
DROP_HINT_PILL_H = 44
DROP_HINT_PILL_RADIUS = 22
DROP_HINT_PILL_PAD_X = 18
DROP_HINT_ICON = 18
DROP_HINT_TEXT = "Drop to load subtitles"
DROP_HINT_PX = 13
DROP_HINT_SUB_PX = 12
DROP_START_HINT = "Open a video first"
DROP_START_TOAST = "Open a video first, then drop the subtitle file"
HEADER_MENU_GAP = 4
HEADER_MENU_TOP = 46

# ---- modal card: resume prompt / File-not-found (spec 6, 6.1; resume-prompt.html) ----------
DIALOG_SCRIM = QColor(8, 9, 13, round(0.62 * 255))
DIALOG_W = 400
DIALOG_PAD_TOP = 26
DIALOG_PAD_X = 26
DIALOG_PAD_BOTTOM = 22
DIALOG_GAP = 18               # between blocks
DIALOG_TEXT_GAP = 6           # title -> subtitle
DIALOG_TITLE_PX = 19
DIALOG_SUB_PX = 13
DIALOG_BODY_LINE = 1.5        # file-not-found body line height
DIALOG_PROGRESS_H = 4
DIALOG_TITLE_ICON = 18
DIALOG_TITLE_ICON_GAP = 10
DIALOG_SHADOW_DY = 24
DIALOG_SHADOW_BLUR = 60
DIALOG_SHADOW_ALPHA = 0.5
DIALOG_BTN_H = 42
DIALOG_BTN_RADIUS = 21
DIALOG_BTN_GAP = 10
DIALOG_BTN_PX = 13
DIALOG_BTN_SECONDARY_PAD_X = 18     # Start over / Cancel, weight 500
DIALOG_BTN_PRIMARY_PAD_X = 20       # Resume / Remove from list, weight 600
DIALOG_HINT_PX = 11
DIALOG_HINT_GAP = 6
DIALOG_PRIMARY_HINT_OPACITY = 0.6
ABOUT_W = 360                 # About dialog (spec 1)
ABOUT_LOGO_PX = 28

# ---- error toast (spec 6.1; error-toast.html) -------------------------------------------
HOLD_MS = 300                 # press longer than this (key / left button still down) = temporary 2x fast-forward
HOLD_SLOP_PX = 6              # the mouse may move this far during the press and still count as a hold

TOAST_H = 44
TOAST_RADIUS = 22
TOAST_PAD_L = 14
TOAST_PAD_R = 18
TOAST_GAP = 10
TOAST_ICON = 18
TOAST_PX = 13
TOAST_BOTTOM = 28
TOAST_VISIBLE_MS = 4000
TOAST_SHADOW_DY = 12
TOAST_SHADOW_BLUR = 32
TOAST_SHADOW_ALPHA = 0.45

# ---- start screen (spec 7; plan "Start screen"; start-screen.html) -----------------------
START_PAD_TOP = 28
START_PAD_X = 40
START_PAD_BOTTOM = 32
START_BLOCK_GAP = 22
START_H1_PX = 26
START_OPEN_H = 40
START_OPEN_PAD_X = 18
START_OPEN_GAP = 8
START_OPEN_ICON = 16
START_OPEN_PX = 13
START_BTN_GAP = 10               # between the Open folder and Open file pills (added 2026-12-06)
START_COLS = 4
START_ARROW_D = 36               # carousel arrows (spec 7 'More than 4 items', added 2026-12-06)
START_ARROW_GAP = 8
START_ARROW_ICON = 14
START_ARROW_DISABLED_ALPHA = 0.45
START_GRID_GAP = 24
START_CARD_GAP = 10
START_CARD_TITLE_PX = 14
START_CARD_META_PX = 12
START_CARD_META_TOP = 3
START_CARD_ROW_GAP = 8
START_REMOVE = 32
START_REMOVE_ICON = 14
START_THUMB_PROGRESS_H = 4
START_BOTTOM_TOP = 8
START_RECENT_HEAD_PX = 15
START_RECENT_HEAD_BOTTOM = 4
START_RECENT_GAP = 10
START_RECENT_ROW_H = 48
START_RECENT_ROW_RADIUS = 10
START_RECENT_PAD_X = 14
START_RECENT_GAP_X = 14
START_RECENT_ICON = 18
START_RECENT_NAME_PX = 13
START_RECENT_STATUS_PX = 12
START_DROP_BORDER_W = 1.5
START_DROP_RADIUS = 16
START_DROP_ICON = 28
START_DROP_GAP = 8
START_DROP_PX = 13

# ---- playlist controls + panel (spec 9; playlist-motion.html) ---------------------------------
PANEL_BG = QColor(25, 27, 37, round(0.97 * 255))
PANEL_ROW_HOVER = QColor("#1F2231")
PANEL_W = 360
PANEL_BOTTOM = 84                  # panel stops above the controls row
PANEL_RADIUS = 14                  # bottom-left
PANEL_HEAD_H = 64
PANEL_HEAD_PAD_L = 18
PANEL_HEAD_PAD_R = 8
PANEL_TITLE_PX = 15
PANEL_SUB_PX = 12
PANEL_SUB_TOP = 2
PANEL_CLOSE = 40
PANEL_CLOSE_ICON = 16
PANEL_LIST_PAD = (6, 8, 10)        # top, x, bottom
PANEL_SEC_PX = 11
PANEL_SEC_SPACING = 0.8
PANEL_SEC_PAD = (12, 10, 6)        # top, x, bottom
PANEL_ROW_H = 52
PANEL_ROW_RADIUS = 10
PANEL_ROW_PAD_X = 10
PANEL_ROW_GAP = 12
PANEL_NUM_W = 26
PANEL_NUM_PX = 12
PANEL_ROW_TITLE_PX = 13
PANEL_ROW_META_PX = 11
PANEL_ROW_TEXT_GAP = 3
PANEL_BAR_W = 36
PANEL_BAR_H = 3
PANEL_FOOT_PAD = (10, 18, 12)      # top, x, bottom
PANEL_FOOT_PX = 11
PANEL_FOOT_TEXT = "N next \u00b7 P previous \u00b7 L close"
ICON_PREVNEXT = 20
ICON_PLAYLIST = 21
DISABLED_OPACITY = 0.45            # spec 4.1 "disabled items"; spec 9 only says "disabled"

# ---- folder card (spec 10; start-folder.html) -------------------------------------------------
FOLDER_PLATE1 = QColor("#272A3D")  # 5 px up, inset 8, radius 13
FOLDER_PLATE1_DY = 5
FOLDER_PLATE1_INSET = 8
FOLDER_PLATE1_RADIUS = 13
FOLDER_PLATE2 = QColor("#1E2131")  # 10 px up, inset 16, radius 12
FOLDER_PLATE2_DY = 10
FOLDER_PLATE2_INSET = 16
FOLDER_PLATE2_RADIUS = 12
FOLDER_PILL_BG = QColor(14, 15, 22, round(0.85 * 255))
FOLDER_PILL_TEXT = ACCENT           # not in the spec: the mockup's pill sits inside the accent-coloured link
FOLDER_PILL_H = 24
FOLDER_PILL_RADIUS = 12
FOLDER_PILL_PAD_X = 9
FOLDER_PILL_GAP = 6
FOLDER_PILL_PX = 11
FOLDER_PILL_ICON = 13
FOLDER_PILL_RIGHT = 8
FOLDER_PILL_BOTTOM = 12


# ---- motion (spec section 11; durations in ms, curves as CSS cubic-bezier control points) -------
MOTION_EASE_ENTER = (0.2, 0.0, 0.0, 1.0)         # `enter`: fast start, soft landing
MOTION_EASE_EXIT = (0.42, 0.0, 1.0, 1.0)         # `exit` = ease-in
MOTION_EASE_OUT = (0.0, 0.0, 0.58, 1.0)          # CSS `ease-out` (opacity-only rows of the table)
MOTION_EASE_SPRING = (0.34, 1.56, 0.64, 1.0)     # small overshoot, badge only

MOTION_OVERLAY_IN_MS = 150
MOTION_OVERLAY_OUT_MS = 250
MOTION_MENU_IN_MS = 160
MOTION_MENU_OUT_MS = 100
MOTION_MENU_DY = 6
MOTION_MENU_SCALE = 0.96
MOTION_SUBMENU_IN_MS = 140
MOTION_SUBMENU_OUT_MS = 100
MOTION_SUBMENU_DX = -8
MOTION_ROW_HOVER_MS = 80                          # menu items, playlist rows
MOTION_PANEL_FADE_IN_MS = 220
MOTION_PANEL_SLIDE_IN_MS = 240
MOTION_PANEL_OUT_MS = 160
MOTION_PANEL_DX = 24
MOTION_BTN_HOVER_MS = 100
MOTION_BTN_HOVER_ALPHA = 0.10                     # white, behind the icon
MOTION_BTN_PRESS_MS = 80
MOTION_BTN_PRESS_SCALE = 0.92
MOTION_PLAYPAUSE_MS = 140
MOTION_PLAYPAUSE_SCALE = 0.6
MOTION_GEAR_MS = 240
MOTION_GEAR_DEG = 45
MOTION_BADGE_FADE_MS = 120
MOTION_BADGE_SCALE_IN_MS = 200
MOTION_BADGE_OUT_MS = 120
MOTION_BADGE_SCALE = 0.6
MOTION_TL_MS = 120
MOTION_TL_KNOB_SCALE = 0.86
MOTION_VOL_MS = 160
MOTION_BUBBLE_D = 120
MOTION_BUBBLE_INSET = 48
MOTION_BUBBLE_DY = -20                            # prototype: top 50 % with margin-top -80 on a 120 px circle
MOTION_BUBBLE_BG = QColor(0, 0, 0, round(0.45 * 255))
MOTION_BUBBLE_PX = 17
MOTION_BUBBLE_IN_MS = 180
MOTION_BUBBLE_HOLD_MS = 370
MOTION_BUBBLE_OUT_MS = 180
MOTION_BUBBLE_SCALE = 0.8
FLASH_D = 96                                      # play / pause flash (user request 2026-12-08): dark circle ...
FLASH_BG = QColor(0, 0, 0, round(0.45 * 255))
FLASH_ICON_PX = 40                                # ... with the new state's icon (drawn shapes), white
FLASH_ICON = QColor(255, 255, 255)
FLASH_PLAY_W = 34                                 # play triangle width (height = FLASH_ICON_PX)
FLASH_BAR_W = 11                                  # pause bars
FLASH_BAR_GAP = 10
FLASH_IN_MS = 120                                 # opacity 0 -> 1, scale FROM -> 1, `enter`
FLASH_OUT_MS = 350                                # then opacity 1 -> 0, scale 1 -> TO
FLASH_SCALE_FROM = 0.8
FLASH_SCALE_TO = 1.1
MOTION_VIEW_MS = 200                              # start screen <-> player cross-fade
MOTION_VIEW_SCALE = 0.98
MOTION_TOAST_IN_MS = 220
MOTION_TOAST_DY = 16
MOTION_TOAST_OUT_MS = 180
MOTION_DIALOG_BACKDROP_MS = 180
MOTION_DIALOG_IN_MS = 200
MOTION_DIALOG_OUT_MS = 140
MOTION_DIALOG_SCALE = 0.96
MOTION_CARD_HOVER_MS = 150
MOTION_CAROUSEL_MS = 300                          # one page slide, `enter`
MOTION_CARD_LIFT = 2
MOTION_CARD_BRIGHTNESS = 1.08


# ---- audio mode (spec section 13; design/mockups/audio-mode.html) ----------------------------------------------
AUDIO_BG = VIDEO_BG                               # 13.1 stage background #000
AUDIO_COMPACT_W = 720                             # 13.2 compact when area width < 720 or height < 480
AUDIO_COMPACT_H = 480
AUDIO_MARGIN = 64
AUDIO_MARGIN_COMPACT = 24
AUDIO_BLOCK_TOP = 96
AUDIO_BLOCK_TOP_COMPACT = 60
AUDIO_WAVE_MIN_H = 72
AUDIO_WAVE_MIN_H_COMPACT = 48                     # 13.2 changed 2026-12-08: the control row needs the room
AUDIO_WAVE_FRAC = 0.30
AUDIO_WAVE_FRAC_COMPACT = 0.22
AUDIO_WAVE_MAX_H = 220
AUDIO_WAVE_MAX_H_FS = 320                         # NEW (13.2): fullscreen box cap
AUDIO_TIME_H = 16                                 # 13.15 time row line height
AUDIO_STACK_MIN_MARGIN = 24                       # the stack keeps this much above and below (compact 10)
AUDIO_STACK_MIN_MARGIN_COMPACT = 10
AUDIO_TIME_PX = 13
AUDIO_TIME_PAD = 4                                # hit padding around the elapsed / total labels
AUDIO_HIT_PAD_Y = 16                              # hit box: box height + 16 px above and below
AUDIO_FS_MARGIN_PCT = 0.06                        # fullscreen: side margin clamp(64, 6 % of width, 160)
AUDIO_FS_MARGIN_MAX = 160
AUDIO_FS_TOP_PCT = 0.10                           # fullscreen: block top max(96, 10 % of height)
AUDIO_PANEL_SHRINK_MIN = 560                      # stage shrinks by the panel only while >= 560 px remain (13.2, changed 2026-12-08)
AUDIO_PANEL_BOTTOM = 64                           # 13.15: the panel stops 64 px above the stage bottom in audio mode
AUDIO_BAR_W = 3
AUDIO_BAR_GAP = 2
AUDIO_BAR_RADIUS = 1.5
AUDIO_BAR_MIN_HALF = 1.5
AUDIO_GAMMA = 0.8                                 # 13.3 resample gamma
AUDIO_UNPLAYED_ALPHA = 0.40
AUDIO_HOVER_UNPLAYED_ALPHA = 0.75
AUDIO_HOVER_PLAYED_ALPHA = 0.55
AUDIO_HOVER_BAR_ALPHA = 0.92
AUDIO_COVER = 96
AUDIO_COVER_COMPACT = 56
AUDIO_COVER_RADIUS = 14
AUDIO_COVER_RADIUS_COMPACT = 10
AUDIO_COVER_GAP = 20
AUDIO_COVER_GAP_COMPACT = 14
AUDIO_NOTE_ICON = 36
AUDIO_NOTE_ICON_COMPACT = 24
AUDIO_TITLE_PX = 26
AUDIO_TITLE_LINE = 32
AUDIO_TITLE_PX_COMPACT = 16
AUDIO_TITLE_LINE_COMPACT = 22
AUDIO_TITLE_PX_AR = 29                            # 13.5 Arabic-led titles
AUDIO_TITLE_PX_AR_COMPACT = 18
AUDIO_SUB_PX = 15
AUDIO_SUB_LINE = 20
AUDIO_SUB_PX_COMPACT = 12
AUDIO_SUB_LINE_COMPACT = 16
AUDIO_TEXT_GAP = 6                                # title -> second line
AUDIO_TEXT_GAP_COMPACT = 2
AUDIO_TITLE_TIP_DELAY_MS = 600
AUDIO_TITLE_TIP_MAX_W = 420
AUDIO_TIP_MARGIN = 8                              # 13.7 tooltip stays 8 px inside the stage, 8 px above the box
AUDIO_TIP_GAP = 8
AUDIO_PULSE_RADIUS = 6                            # NEW 13.8 (bars each side of the playhead)
AUDIO_PULSE_FALLOFF = 7
AUDIO_PULSE_MAX = 0.12                            # NEW max scale 1.12
AUDIO_PULSE_ATTACK_MS = 40
AUDIO_PULSE_RELEASE_MS = 300                      # live loudness envelope (changed at the user's request 2026-12-06)
AUDIO_PULSE_STALE_MS = 400                        # no reading for this long: the target falls to 0 (the envelope decays)
AUDIO_BLOCK_IN_MS = MOTION_PANEL_FADE_IN_MS       # 13.12 cover + title block: opacity + translateY
AUDIO_BLOCK_DY = 8
AUDIO_BLOCK_OUT_MS = 100
AUDIO_COVER_FADE_MS = 160                         # the art fading in when it is decoded after the block
AUDIO_GROW_BAR_MS = 300                           # each bar's grow (the carousel slide duration)
AUDIO_GROW_STAGGER_MS = 300                       # NEW: left-to-right spread
AUDIO_SHRINK_MS = 160                             # bars back to the flat line on file change / error
AUDIO_HOVER_MS = MOTION_BTN_HOVER_MS              # per-bar hover tint
AUDIO_TIP_FADE_MS = 100
AUDIO_PANEL_MARGIN_IN_MS = MOTION_PANEL_SLIDE_IN_MS   # block side margin when the panel opens
AUDIO_PANEL_MARGIN_OUT_MS = MOTION_PANEL_OUT_MS
AUDIO_WAVE_FADE_OUT_MS = 100                      # waveform fade-out, re-flow while invisible, fade-in
AUDIO_WAVE_FADE_IN_MS = 160
AUDIO_SEEK_END_GUARD_S = 1.0                      # QA #8: waveform seeks stop this far before the end
AUDIO_FAIL_OSD = "Waveform unavailable"
AUDIO_COVER_WAIT_MS = 1500                        # an announced cover that never arrives: show the tile

# ---- 13.15 control row under the waveform (user change 2026-12-08); every entry is (regular, compact) ----
ACCENT_HOVER = QColor("#5EEAD4")                  # the link-hover tint: hover of the Play circle and the speed pill
AUDIO_ROW_GAP_TIME = (8, 6)                       # waveform box -> time row
AUDIO_ROW_GAP_CTL = (20, 10)                      # time row -> control row
AUDIO_ROW_H = (72, 56)
AUDIO_ROW_INSET = (64, 54)                        # the row is never closer than this to the stage's left / right edge
AUDIO_SKIP = (52, 44)
AUDIO_SKIP_ICON = (30, 26)
AUDIO_SKIP_LABEL_PX = (10, 9)
AUDIO_PP = (72, 56)
AUDIO_PP_ICON = (30, 26)
AUDIO_CENTER_GAP = (24, 16)
AUDIO_SIDE_BTN = (48, 40)                         # volume, gear
AUDIO_SIDE_ICON = (22, 20)
AUDIO_VOL_SLIDER = (64, 48)
AUDIO_PN = (44, 40)                               # previous / next (playlist), flanking the centre group
AUDIO_PN_ICON = (22, 20)
AUDIO_PN_GAP = (12, 8)
AUDIO_PILL_H = (26, 24)
AUDIO_PILL_PAD = (10, 8)
AUDIO_PILL_HIT_H = 32
AUDIO_PILL_GAP = 2                                # pill -> gear
AUDIO_PILL_PX = 13
AUDIO_SMALL_BTN = 40                              # fullscreen, audio track, playlist
AUDIO_SMALL_ICON = 20
AUDIO_FS_INSET = (16, 6)
AUDIO_TOP_INSET = (12, 8)
AUDIO_TOP_GAP = 8
AUDIO_MENU_GAP = 8                                # speed menu above the gear
AUDIO_MENU_INSET = 8                              # ... and kept this far inside the stage

# Adjust popup back button (§12.2: "‹" left of the title returns to the subtitle menu; added at the user's request 2026-12-08)
ADJ_BACK_BTN = 24          # hit/hover square, px
ADJ_BACK_ICON = 16         # chevron size, px
ADJ_BACK_GAP = 4           # space between the button and the title text
