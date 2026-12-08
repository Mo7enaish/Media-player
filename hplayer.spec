# -*- mode: python ; coding: utf-8 -*-
# Build:  .venv\Scripts\pyinstaller hplayer.spec --noconfirm   ->  dist\7enaishPlayer\7enaishPlayer.exe (one folder)
from pathlib import Path

ROOT = Path(SPECPATH)

# Windows version resource (CompanyName, ProductName, ...), generated from hplayer.__version__
import importlib.util
_spec = importlib.util.spec_from_file_location("make_version_info", str(ROOT / "scripts" / "make_version_info.py"))
_mvi = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mvi)
VERSION_FILE = str(_mvi.write())

# Qt modules the player never imports; excluding them keeps PyInstaller from dragging in
# their DLLs/plugins (QtWebEngine alone is >200 MB).
UNUSED_QT = [
    "WebEngineCore", "WebEngineWidgets", "WebEngineQuick", "WebChannel", "WebSockets", "WebView", "Pdf",
    "PdfWidgets", "Quick", "QuickWidgets", "QuickControls2", "Quick3D", "QuickTest", "Qml", "QmlModels",
    "3DCore", "3DRender", "3DInput", "3DLogic", "3DAnimation", "3DExtras", "Multimedia",
    "MultimediaWidgets", "Charts", "DataVisualization", "Graphs", "Designer", "Help", "Sql", "Test",
    "Bluetooth", "Nfc", "Positioning", "Location", "Sensors", "SerialPort", "SerialBus", "RemoteObjects",
    "Scxml", "SpatialAudio", "TextToSpeech", "HttpServer", "VirtualKeyboard", "NetworkAuth",
    "StateMachine", "SvgWidgets", "Concurrent", "DBus", "PrintSupport", "Xml", "Network", "OpenGL_",
]
excludes = [f"PySide6.Qt{m}" for m in UNUSED_QT if not m.endswith("_")] + ["tkinter", "pytest", "pytestqt"]

# PyAV (Audio mode waveform peaks): its Cython submodules are imported lazily and its FFmpeg DLLs live in av.libs,
# so the exe needs no ffmpeg on PATH.
from PyInstaller.utils.hooks import collect_dynamic_libs, collect_submodules
AV_IMPORTS = collect_submodules("av")
AV_BINARIES = collect_dynamic_libs("av")

a = Analysis(
    ["main.py"],
    pathex=[str(ROOT)],
    binaries=[(str(ROOT / "vendor" / "libmpv-2.dll"), ".")] + AV_BINARIES,   # -> _internal\libmpv-2.dll, av.libs\*.dll
    datas=[(str(ROOT / "hplayer" / "assets"), "hplayer/assets"),
           (str(ROOT / "LICENSE"), "."), (str(ROOT / "THIRD_PARTY_NOTICES.md"), ".")],      # fonts + icons (hplayer.paths.assets_dir)
    hiddenimports=["mpv", "PySide6.QtSvg", "PySide6.QtOpenGL", "PySide6.QtOpenGLWidgets"] + AV_IMPORTS,
    hookspath=[],
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="7enaishPlayer",
    debug=False,
    strip=False,
    upx=False,
    console=False,          # GUI app: no console window
    icon=str(ROOT / "hplayer" / "assets" / "icons" / "app" / "7enaish.ico"),
    version=VERSION_FILE,
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="7enaishPlayer")
