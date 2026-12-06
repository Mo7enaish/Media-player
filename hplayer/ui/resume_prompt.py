"""ResumePrompt and FileNotFoundDialog, both built on ModalCard (UI spec 6, 6.1).

ResumePrompt(parent, position, duration, title): answered(bool) -- True = Resume (Enter), False = Start over (Esc).
FileNotFoundDialog(parent, name): remove_requested() (Enter) / cancelled() (Esc).
"""
from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QWidget

from hplayer.ui.modal_card import ModalCard
from hplayer.ui.timeline import format_time

__all__ = ["ModalCard", "ResumePrompt", "FileNotFoundDialog"]


class ResumePrompt(ModalCard):
    answered = Signal(bool)

    def __init__(self, parent: QWidget, position: float, duration: float | None, title: str) -> None:
        if duration and duration > 0:
            sub = f"{title} · {format_time(max(0.0, duration - position))} left"
            frac = position / duration
        else:
            sub, frac = title, None
        super().__init__(parent, f"Resume from {format_time(position)}?", subtitle=sub, progress=frac,
                         secondary_label="Start over", primary_label="Resume")
        self.primary.connect(lambda: self.answered.emit(True))
        self.secondary.connect(lambda: self.answered.emit(False))


class FileNotFoundDialog(ModalCard):
    remove_requested = Signal()
    cancelled = Signal()

    def __init__(self, parent: QWidget, name: str) -> None:
        super().__init__(parent, "File not found", body=f"\"{name}\" was moved, renamed or deleted.",
                         warn_icon=True, secondary_label="Cancel", primary_label="Remove from list")
        self.primary.connect(self.remove_requested)
        self.secondary.connect(self.cancelled)
