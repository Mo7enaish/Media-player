"""Capture frame sequences of design/mockups/playlist-motion.html at exact animation times.

The prototype is copied (fonts link removed, :hover rules mirrored to classes, auto-hide timers disabled);
for each scenario the state is set up without transitions, the action is performed, then every running CSS
transition is paused and seeked to t ms (Web Animations API) before a headless Edge screenshot.

Run: .venv\Scripts\python scripts\capture_motion_ref.py [scenario ...]
Output: design/motion/<scenario>-ref/frame_<t>.png  (1328x848 page, container origin at 24,24)
"""
from __future__ import annotations

import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "design" / "mockups" / "playlist-motion.html"
OUT = ROOT / "design" / "motion"
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"

# scenario -> (setup JS, action JS, times in ms)
RANGE_MENU = list(range(0, 193, 16))
SCEN = {
    "menu-open": ("st.panel=false;st.menu=false;", "st.menu=true;render();", RANGE_MENU),
    "menu-close": ("st.panel=false;st.menu=true;", "st.menu=false;render();", list(range(0, 129, 16))),
    "panel-open": ("st.panel=false;st.menu=false;", "st.panel=true;render();", list(range(0, 257, 16))),
    "panel-close": ("st.panel=true;st.menu=false;", "st.panel=false;render();", list(range(0, 193, 16))),
    "overlay-hide": ("st.panel=false;st.menu=false;st.ui=true;", "st.ui=false;render();", list(range(0, 273, 16))),
    "overlay-show": ("st.panel=false;st.menu=false;st.ui=false;", "st.ui=true;render();", list(range(0, 177, 16))),
    "playpause": ("st.panel=false;st.playing=true;", "st.playing=false;render();", list(range(0, 161, 16))),
    "badge-in": ("st.panel=false;st.speed='Normal';", "st.speed='1.5';render();", list(range(0, 225, 16))),
    "badge-out": ("st.panel=false;st.speed='1.5';", "st.speed='Normal';render();", list(range(0, 145, 16))),
    "volume-open": ("st.panel=false;", "document.querySelector('.vol').classList.add('hv');", list(range(0, 177, 16))),
    "volume-close": ("st.panel=false;document.querySelector('.vol').classList.add('hv');",
                     "document.querySelector('.vol').classList.remove('hv');", list(range(0, 177, 16))),
    "gear": ("st.panel=false;st.menu=false;", "st.menu=true;render();", list(range(0, 257, 16))),
    "bubble-in": ("st.panel=false;", "document.getElementById('bFwd').classList.add('show');", list(range(0, 193, 16))),
    "bubble-out": ("st.panel=false;document.getElementById('bFwd').classList.add('show');",
                   "document.getElementById('bFwd').classList.remove('show');", list(range(0, 193, 16))),
    "timeline-hover": ("st.panel=false;", "document.getElementById('tl').classList.add('hv');", list(range(0, 129, 16))),
}

DRIVER = """
<style id="kill">*{transition:none!important}</style>
<script>
(function(){
 arm=function(){}; clearTimeout(timer);
 const P=new URLSearchParams(location.hash.slice(1)); const t=+P.get('t'); const S=P.get('s');
 const SC=%SCEN%;
 const [setup,action]=SC[S];
 (0,eval)(setup); render();
 document.body.offsetHeight;
 document.getElementById('kill').remove();
 document.body.offsetHeight;
 (0,eval)(action);
 document.body.offsetHeight;
 getComputedStyle(document.body).opacity;
 document.getAnimations({subtree:true}).forEach(a=>{a.pause();a.currentTime=t;});
})();
</script>
"""


def build_page() -> Path:
    html = SRC.read_text(encoding="utf-8")
    html = re.sub(r"<link[^>]*fonts[^>]*>", "", html)
    html = html.replace(".vol:hover .vs", ".vol.hv .vs").replace("#tl:hover .track", "#tl.hv .track") \
        .replace("#tl:hover .knob", "#tl.hv .knob")
    import json
    sc = json.dumps({k: [v[0], v[1]] for k, v in SCEN.items()})
    drv = DRIVER.replace("%SCEN%", sc)
    html = html.replace("</body>", drv + "</body>")
    p = Path(tempfile.gettempdir()) / "hp_motion_ref.html"
    p.write_text(html, encoding="utf-8")
    return p


def shot(page: Path, scen: str, t: int, out: Path, n: int) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    url = page.as_uri() + f"#s={scen}&t={t}"
    prof = Path(tempfile.gettempdir()) / f"hp_edge_{n}"
    subprocess.run([EDGE, "--headless=new", "--disable-gpu", "--hide-scrollbars", f"--user-data-dir={prof}",
                    "--force-device-scale-factor=1", "--window-size=1328,848", "--virtual-time-budget=400",
                    f"--screenshot={out}", url], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                   timeout=60)


def main() -> None:
    names = sys.argv[1:] or list(SCEN)
    page = build_page()
    jobs = []
    for s in names:
        for t in SCEN[s][2]:
            jobs.append((s, t, OUT / f"{s}-ref" / f"frame_{t:03d}.png"))
    with ThreadPoolExecutor(6) as ex:
        list(ex.map(lambda a: shot(page, a[1][0], a[1][1], a[1][2], a[0] % 6), enumerate(jobs)))
    print("done", len(jobs))


if __name__ == "__main__":
    main()
