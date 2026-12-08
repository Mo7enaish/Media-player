"""Folder playlist model: sections (folders) with ordered items, Explorer order. No Qt."""
from __future__ import annotations

import os
from dataclasses import dataclass

from .media_ext import is_media
from .natsort import natural_key
from .pathkey import norm_key


@dataclass(frozen=True)
class PlaylistItem:
    path: str
    name: str


@dataclass(frozen=True)
class Section:
    title: str | None            # relative folder path ("Week 1\Part 2"); None = files directly in the root
    items: tuple[PlaylistItem, ...]


class Playlist:
    """Read-only. Flat index <-> (section, item) mapping over all items in order."""

    def __init__(self, folder: str | None, sections: list[Section]) -> None:
        self.folder = folder            # None = ad-hoc selection (no single folder, no store entry)
        self.sections: tuple[Section, ...] = tuple(s for s in sections if s.items)
        self._flat: list[PlaylistItem] = []
        self._loc: list[tuple[int, int]] = []
        for si, s in enumerate(self.sections):
            for ii, it in enumerate(s.items):
                self._flat.append(it)
                self._loc.append((si, ii))
        self._by_path: dict[str, int] | None = None     # norm_key(path) -> index, built on first lookup

    @property
    def name(self) -> str:
        if self.folder is None:
            return "Selection"
        return os.path.basename(self.folder.rstrip("\\/")) or self.folder

    def __len__(self) -> int:
        return len(self._flat)

    @property
    def items(self) -> list[PlaylistItem]:
        return list(self._flat)

    def item(self, index: int) -> PlaylistItem:
        return self._flat[index]

    def locate(self, index: int) -> tuple[int, int]:
        """flat index -> (section index, item index in section)."""
        return self._loc[index]

    def flat_index(self, section: int, item: int) -> int:
        return sum(len(s.items) for s in self.sections[:section]) + item

    def index_of(self, path: str) -> int | None:
        if self._by_path is None:
            self._by_path = {}
            for i, it in enumerate(self._flat):
                self._by_path.setdefault(norm_key(it.path), i)
        return self._by_path.get(norm_key(path))


def scan_folder(folder: str) -> Playlist:
    """Media files in `folder` and in its DIRECT subfolders only (one level deep; deeper folders are ignored).
    Sections: root files first (title None), then each direct subfolder that holds media, Explorer order."""
    folder = os.path.abspath(folder)
    sections: list[Section] = []

    def walk(d: str, rel: str | None, descend: bool) -> None:
        files, dirs = [], []
        try:
            with os.scandir(d) as it:
                for e in it:
                    try:
                        if e.is_dir(follow_symlinks=False):
                            dirs.append(e.name)
                        elif e.is_file() and is_media(e.name):
                            files.append(e.name)
                    except OSError:
                        continue
        except OSError:
            return
        files.sort(key=natural_key)
        dirs.sort(key=natural_key)
        if files:
            sections.append(Section(rel, tuple(PlaylistItem(os.path.join(d, f), f) for f in files)))
        if descend:
            for sd in dirs:
                walk(os.path.join(d, sd), sd, False)

    walk(folder, None, True)
    return Playlist(folder, sections)


def build_selection(paths: list[str]) -> tuple[Playlist, bool]:
    """Ad-hoc playlist from files and folders (all must exist). Items are sorted in Explorer order by full path;
    a folder is expanded in place (scan_folder sections, titles prefixed with the folder's name); consecutive
    loose files form one root section (title None). Returns (playlist, any_folder)."""
    seen: set[str] = set()
    sections: list[Section] = []
    run: list[PlaylistItem] = []
    any_folder = False

    key = norm_key              # the same file / folder however it was spelled
    placed: set[str] = set()    # files already in the list: the first placement (the parent folder's) wins

    def flush() -> None:
        if run:
            sections.append(Section(None, tuple(run)))
            run.clear()

    # folders first claim their files so a file picked together with its folder is not listed twice
    ordered = sorted((os.path.abspath(p) for p in paths), key=natural_key)
    scans: dict[str, Playlist] = {}
    for p in ordered:
        if os.path.isdir(p) and key(p) not in scans:
            scans[key(p)] = scan_folder(p)
            for it in scans[key(p)].items:
                seen.add(key(it.path))
    done: set[str] = set()
    for p in ordered:
        if os.path.isdir(p):
            if key(p) in done:
                continue
            done.add(key(p))
            any_folder = True
            flush()
            base = os.path.basename(p.rstrip("\\/")) or p
            for s in scans[key(p)].sections:
                items = tuple(it for it in s.items if key(it.path) not in placed)
                placed.update(key(it.path) for it in items)
                if items:
                    sections.append(Section(base if s.title is None else base + "\\" + s.title, items))
        elif key(p) not in done and is_media(p):
            if key(p) in seen:
                continue
            done.add(key(p))
            placed.add(key(p))
            run.append(PlaylistItem(p, os.path.basename(p)))
    flush()
    return Playlist(None, sections), any_folder
