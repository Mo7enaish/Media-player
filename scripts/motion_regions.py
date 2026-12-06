"""Crop regions (container coords = window coords, 1280x800) and sheet scale per motion scenario."""
REGIONS = {
    "menu-open": ((900, 280, 380, 520), 1), "menu-close": ((900, 280, 380, 520), 1),
    "gear": ((1100, 730, 180, 70), 3),
    "panel-open": ((900, 52, 380, 700), 1), "panel-close": ((900, 52, 380, 700), 1),
    "overlay-hide": ((0, 660, 1280, 140), 1), "overlay-show": ((0, 660, 1280, 140), 1),
    "playpause": ((60, 730, 200, 70), 3),
    "badge-in": ((1140, 730, 140, 70), 3), "badge-out": ((1140, 730, 140, 70), 3),
    "volume-open": ((250, 730, 250, 70), 2), "volume-close": ((250, 730, 250, 70), 2),
    "bubble-in": ((1060, 310, 200, 180), 1), "bubble-out": ((1060, 310, 200, 180), 1),
    "timeline-hover": ((300, 725, 500, 45), 2),
    # app only (the prototype has no equivalent)
    "file-menu": ((0, 0, 700, 330), 1), "recent-submenu": ((0, 0, 700, 330), 1),
    "toast": ((300, 640, 700, 160), 1), "dialog": ((300, 150, 700, 500), 1),
    "start-to-player": ((0, 0, 1280, 800), 0.4), "player-to-start": ((0, 0, 1280, 800), 0.4),
    "card-hover": ((20, 60, 420, 330), 1),
}
