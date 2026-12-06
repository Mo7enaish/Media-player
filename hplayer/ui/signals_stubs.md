# UI signal contracts (Step A) — owned by lead; ask before changing

- `ui/timeline.py` Timeline(QWidget): seek_requested(float), drag_started(), drag_moved(float), drag_finished(float), hover_changed(bool)
- `ui/control_bar.py` ControlBar(QWidget): play_pause(), back30(), fwd30(), volume_changed(int), mute_toggled(), audio_menu(), sub_menu(), speed_menu(), fullscreen(), hover_changed(bool)
- `ui/menus.py` PopupMenu(QWidget): chosen(object), opened(), closed(). Variants: speed, track, header, submenu.
- `ui/resume_prompt.py` / file-not-found dialog share `ModalCard` base.
