"""Subtitle margin rule ("Subtitles follow the overlay", plan). Pure function.

Stub owned by Opus/lead.
"""

DEFAULT_SUB_MARGIN = 22          # mpv default sub-margin-y (720-line units)
CONTROLS_PX = 56 + 14 + 30       # control row + timeline + gap above timeline (px)


def sub_margin(overlay_visible: bool, video_h_px: int) -> int:
    """Return mpv sub-margin-y in 720-line script units.

    hidden  -> DEFAULT_SUB_MARGIN
    visible -> round(CONTROLS_PX * 720 / video_h_px)  (at 800 px, bottom ~104 px)
    """
    if not overlay_visible:
        return DEFAULT_SUB_MARGIN
    if video_h_px <= 0:
        return DEFAULT_SUB_MARGIN
    return max(DEFAULT_SUB_MARGIN, round(CONTROLS_PX * 720 / video_h_px))
