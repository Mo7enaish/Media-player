"""Render all mockups in design/mockups (incl. audio-mode.html, default state) with headless Edge using the BUNDLED Sora/Noto Naskh (the original design/renders
used a fallback font because Google Fonts was unreachable). Output: design/renders_sora/*.png (1280x848)."""
import re, subprocess, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
F = (ROOT / "hplayer" / "assets" / "fonts").as_uri() + "/"
CSS = (f"<style>@font-face{{font-family:Sora;src:url('{F}Sora%5Bwght%5D.ttf');font-weight:100 800}}"
       f"@font-face{{font-family:'Noto Naskh Arabic';src:url('{F}NotoNaskhArabic%5Bwght%5D.ttf');font-weight:400 700}}</style>")
out = ROOT / "design" / "renders_sora"
out.mkdir(exist_ok=True)
tmp = Path(tempfile.mkdtemp())
for m in sorted((ROOT / "design" / "mockups").glob("*.html")):
    t = re.sub(r'<link href="https://fonts.googleapis[^>]*>', CSS, m.read_text(encoding="utf-8"))
    (tmp / m.name).write_text(t, encoding="utf-8")
    subprocess.run([EDGE, "--headless", "--disable-gpu", "--allow-file-access-from-files", "--hide-scrollbars",
                    "--virtual-time-budget=3000", f"--screenshot={out / (m.stem + '.png')}",
                    "--window-size=1280,848", (tmp / m.name).as_uri()], check=True, capture_output=True)
    print(m.stem)

# audio-mode.html has several states selected by the URL hash (#ready is the default render above): one PNG per state
AUDIO_STATES = {"ready": "1280,848", "flat": "1280,848", "nocover": "1280,848", "arabic": "1280,848",
                "narrow": "1280,848", "speed": "1280,848", "fullscreen": "1920,1128"}
for state, size in AUDIO_STATES.items():
    subprocess.run([EDGE, "--headless", "--disable-gpu", "--allow-file-access-from-files", "--hide-scrollbars",
                    "--virtual-time-budget=3000", f"--screenshot={out / ('audio-mode-' + state + '.png')}",
                    f"--window-size={size}", (tmp / "audio-mode.html").as_uri() + "#" + state], check=True, capture_output=True)
    print("audio-mode #" + state)
