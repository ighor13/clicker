"""Live watcher: runs the worker scenario and publishes the current browser screenshot to /watch/latest.jpg.

Open http://<vm>:8080/ (served by `python -m http.server --directory /watch 8080`) to watch.
"""
from __future__ import annotations

import argparse
import asyncio
import os
from pathlib import Path

from clicker.browser import BrowserSession
from clicker.config import Config
from clicker.logs import Logger
from clicker.profiles import ProfileManager
from clicker.scenario import CaptchaFound, Scenario

WATCH = Path(os.environ.get("WATCH_DIR", "/watch"))
INDEX_HTML = """<!doctype html><html><head><meta charset="utf-8"><title>clicker watch</title>
<style>html,body{margin:0;background:#111;color:#aaa;font:12px monospace}img{display:block;width:100%;max-width:1280px}</style>
</head><body><div id="s">loading…</div><div id="u" style="color:#7f7"></div>
<img id="i" src="latest.jpg">
<script>setInterval(()=>{document.getElementById('i').src='latest.jpg?t='+Date.now()},1500);
setInterval(async()=>{document.getElementById('s').textContent='updated '+new Date().toLocaleTimeString();
try{document.getElementById('u').textContent=await (await fetch('now.txt?t='+Date.now())).text()}catch(e){}},1500);
</script>
</body></html>"""


async def screenshot_loop(session, stop: asyncio.Event):
    WATCH.mkdir(parents=True, exist_ok=True)
    while not stop.is_set():
        try:
            pages = list(getattr(session.ctx, "pages", []) or [])
            # prefer real (non-blank) pages: about:blank screenshots are white
            real = [p for p in pages if p.url and p.url not in ("about:blank",) and p.url.startswith("http")]
            page = (real or pages or [None])[-1]
            if page is not None:
                data = await page.screenshot(type="jpeg", quality=75, timeout=5000)
                tmp = WATCH / ".latest.tmp"
                tmp.write_bytes(data)
                tmp.replace(WATCH / "latest.jpg")
                try:
                    (WATCH / "now.txt").write_text(page.url + "\n", encoding="utf-8")
                except Exception:
                    pass
        except Exception:
            pass
        await asyncio.sleep(1.5)


async def amain():
    ap = argparse.ArgumentParser()
    ap.add_argument("--engine", default="firefox")
    ap.add_argument("--profile", default="watch")
    ap.add_argument("--proxy", default="")
    ap.add_argument("--phrase", default="")
    ap.add_argument("--headed", action="store_true",
                    help="real headed browser on DISPLAY (for VNC); default: headless='virtual'")
    a = ap.parse_args()

    WATCH.mkdir(parents=True, exist_ok=True)
    (WATCH / "index.html").write_text(INDEX_HTML, encoding="utf-8")

    cfg = Config()
    tasks = cfg.build_tasks(shuffle=True)
    if a.phrase:
        sel = [t for t in tasks if a.phrase.lower() in t.phrase.lower()]
        tasks = sel or tasks
    # like the worker: go through the shuffled list, one phrase once per pass
    log = Logger(99)
    pm = ProfileManager()
    profile = pm.get_or_create(a.profile, engine=a.engine, proxy=a.proxy or None)
    session = BrowserSession(profile, pm, proxy=a.proxy or None,
                             headless=(False if a.headed else "virtual"))
    await session.start()
    page = await session.new_page()
    stop = asyncio.Event()
    shot = asyncio.create_task(screenshot_loop(session, stop))
    sc = Scenario(cfg, log)
    try:
        while True:
            for task in tasks:
                try:
                    await sc.run_task(session, page, task)
                except CaptchaFound as e:
                    log.log(f"CAPTCHA {e}")
                    page = await session.new_page()
                except Exception as e:  # noqa: BLE001
                    log.log(f"error {e!r}")
                await asyncio.sleep(5)
    finally:
        stop.set()
        shot.cancel()
        await session.stop()


if __name__ == "__main__":
    asyncio.run(amain())
