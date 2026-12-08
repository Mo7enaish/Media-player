# Third-party notices

7enaish Player is licensed under the GNU General Public License v3.0 (see `LICENSE`).
It uses the following third-party software. The packaged app (`7enaishPlayer.exe` and
its folder) includes the binaries listed here; the source repository does not include
libmpv (see README for where to get it).

| Component | Used for | Licence |
|---|---|---|
| [mpv / libmpv](https://mpv.io) (Windows build by [shinchiro/mpv-winbuild-cmake](https://github.com/shinchiro/mpv-winbuild-cmake)) | playback engine (`libmpv-2.dll`) | GPL-2.0-or-later |
| [Qt](https://www.qt.io) via [PySide6 / Shiboken6](https://doc.qt.io/qtforpython-6/) | user interface | LGPL-3.0 (also GPL-2.0 / GPL-3.0) |
| [python-mpv](https://github.com/jaseg/python-mpv) | Python binding for libmpv | GPL-2.0-or-later or LGPL-2.1-or-later |
| [PyAV](https://github.com/PyAV-Org/PyAV) | audio waveform peaks and cover art | BSD-3-Clause |
| [FFmpeg](https://ffmpeg.org) libraries bundled with PyAV (with x264, x265, dav1d, libvpx, opus, SVT-AV1 and others) | decoding inside PyAV | GPL-2.0-or-later (this build includes GPL components) |
| [PyInstaller](https://pyinstaller.org) bootloader | packaging the exe | GPL-2.0-or-later with the bootloader exception |
| [Sora](https://github.com/sora-xor/sora-font) font | interface text | SIL Open Font License 1.1 (`hplayer/assets/fonts/OFL.txt`) |
| [Noto Naskh Arabic](https://fonts.google.com/noto/specimen/Noto+Naskh+Arabic) font | Arabic text | SIL Open Font License 1.1 |
| [Lucide](https://lucide.dev) icons | interface icons | ISC (`hplayer/assets/icons/LICENSE-lucide.txt`) |

The full licence texts of the Python packages are in their `*.dist-info` folders in the
packaged app and in the virtual environment. Source code for GPL components is available
from the projects linked above; the source of 7enaish Player itself is this repository.
