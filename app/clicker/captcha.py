"""Captcha solving — port of captcha.php.

Two providers, as in the PHP original:
  * rucaptcha  — Yandex SmartCaptcha "click / silhouette" task ("таком порядке"):
                 screenshot the image, ask for click coordinates, click them on the page;
  * Anti-Captcha (antigate.com, legacy in.php/res.php API) — image text captcha:
                 screenshot the captcha area, recognise text, type it in.

The checkbox captcha (`CheckboxCaptcha-Button`) is solved by a normal human-ish click.

NOTE: exact rucaptcha parameters for click-captcha should be verified against the live API
(we could not test it while everything was stopped). Parsing of the answer is tolerant:
both "coordinates:x=1,y=2;x=3,y=4" and "click:1,2;3,4" are accepted.
"""
from __future__ import annotations

import asyncio
import base64
import re
import time
import urllib.parse
import urllib.request

from pathlib import Path
import datetime as _dt
import json as _json

from .settings import (RUCAPTCHA_KEY, ANTICAPTCHA_KEY, ANTICAPTCHA_HOST, CAPTCHA_MAX_ATTEMPTS,
                       CAPTCHA_DRY_RUN, LOGS_DIR, CHECKBOX_WAIT_SEC)

RUCAPTCHA_HOST = "https://rucaptcha.com"


def _post(url: str, data: dict) -> str:
    body = urllib.parse.urlencode(data).encode()
    req = urllib.request.Request(url, data=body, headers={"User-Agent": "curl/8.5"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read().decode("utf-8", errors="replace").strip()


def _get(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "curl/8.5"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read().decode("utf-8", errors="replace").strip()


async def _post_async(url: str, data: dict) -> str:
    return await asyncio.to_thread(_post, url, data)


async def _get_async(url: str) -> str:
    return await asyncio.to_thread(_get, url)


def parse_coordinates(answer: str) -> list[tuple[int, int]]:
    """'coordinates:x=145,y=108;x=301,y=106' / 'click:145,108;301,106' -> [(x,y), ...]"""
    pairs = re.findall(r"x\s*=\s*(\d+)\s*,\s*y\s*=\s*(\d+)", answer)
    if not pairs:
        pairs = re.findall(r"(\d+)\s*,\s*(\d+)", answer)
    return [(int(a), int(b)) for a, b in pairs]


class CaptchaSolver:
    def __init__(self, logger):
        self.log = logger

    # -- rucaptcha: click/silhouette task ---------------------------------
    async def rucaptcha_click(self, image_b64: str, instructions: str = "",
                              img_instr_b64: str | None = None) -> list[tuple[int, int]]:
        if not RUCAPTCHA_KEY:
            raise RuntimeError("RUCAPTCHA_KEY is not set")
        data = {
            "key": RUCAPTCHA_KEY,
            "method": "base64",            # base64 in `body` (NOT `post` = multipart file upload)
            "coordinatescaptcha": "1",
            "json": "1",
            "body": image_b64,
        }
        if instructions:
            data["textinstructions"] = instructions[:1000]
        if img_instr_b64:
            data["imginstructions"] = img_instr_b64
        ans = await _post_async(f"{RUCAPTCHA_HOST}/in.php", data)
        self.log.log(f"rucaptcha in: {ans[:200]}")
        if not ans.startswith("OK|") and '"status":1' not in ans:
            raise RuntimeError(f"rucaptcha error: {ans[:200]}")
        task_id = ans.split("|", 1)[1] if ans.startswith("OK|") else re.search(r'"request"\s*:\s*"?(\d+)', ans).group(1)
        deadline = time.time() + 120
        while time.time() < deadline:
            await asyncio.sleep(5)
            res = await _get_async(
                f"{RUCAPTCHA_HOST}/res.php?" + urllib.parse.urlencode(
                    {"key": RUCAPTCHA_KEY, "action": "get", "id": task_id, "json": "1"}))
            if "CAPCHA_NOT_READY" in res:
                continue
            self.log.log(f"rucaptcha answer: {res[:300]}")
            # modern json answer: {"status":1,"request":[{"x":"65","y":"67"}, ...]}
            pts = []
            try:
                obj = _json.loads(res)
                if obj.get("status") == 1 and isinstance(obj.get("request"), list):
                    pts = [(int(p["x"]), int(p["y"])) for p in obj["request"]]
            except Exception as e:  # noqa: BLE001
                self.log.log(f"rucaptcha json parse error: {e!r}")
            if not pts:
                pts = parse_coordinates(res)
            self.log.log(f"rucaptcha coords: {pts}")
            return pts
        raise TimeoutError("rucaptcha: timeout")

    async def solve_advanced(self, page) -> bool:
        """Yandex SmartCaptcha click/silhouette task: send the image + instruction strip to rucaptcha,
        click the returned points in order and press Отправить. True if the captcha is gone.

        Debug artifacts (LOGS_DIR/captcha/): <ts>_adv_img.png (image sent), <ts>_adv_instr.png (icons strip),
        <ts>_adv_marked.png (markers injected on the page BEFORE clicking), <ts>_adv_clicked.png (after clicks),
        <ts>_adv_after_submit.png, <ts>_adv.json (coords, box, natural, scale, page points, result).
        """
        ts = _dt.datetime.now().strftime("%H%M%S")
        art = self._art_dir()
        meta = {"ts": ts}
        try:
            img = page.locator('img[alt="Задание с картинкой"]').first
            if await page.locator('img[alt="Задание с картинкой"]').count() == 0:
                self.log.log("captcha advanced: image element not found")
                return False
            shot = await img.screenshot(timeout=10000)
            box = await img.bounding_box()
            nat = await img.evaluate("(e) => [e.naturalWidth, e.naturalHeight]")
            (art / f"{ts}_adv_img.png").write_bytes(shot)
            img_instr = None
            sil = page.locator('.AdvancedCaptcha-SilhouetteTask')
            if await sil.count() > 0:
                try:
                    raw = await sil.first.screenshot(timeout=10000)
                    (art / f"{ts}_adv_instr.png").write_bytes(raw)
                    img_instr = base64.b64encode(raw).decode()
                except Exception:
                    img_instr = None
            desc = ''
            dl = page.locator('.AdvancedCaptcha-DescriptionText')
            if await dl.count() > 0:
                try:
                    desc = (await dl.first.inner_text()).strip()
                except Exception:
                    desc = ''
            self.log.log(f"captcha advanced: sending to rucaptcha (img {len(shot)}b, instr={'yes' if img_instr else 'no'}, desc={desc!r})")
            self.log.event("captcha_advanced_send", desc=desc, has_instr=bool(img_instr))
            coords = await self.rucaptcha_click(base64.b64encode(shot).decode(), desc, img_instr)
            meta.update({"coords": coords, "box": box, "natural": nat, "desc": desc})
            if not coords or not box or not nat or not nat[0]:
                self.log.log(f"captcha advanced: bad answer coords={coords} box={box} nat={nat}")
                self.log.event("captcha_advanced_result", solved=False, coords=coords, reason="bad_answer")
                return False
            sc = box['width'] / float(nat[0])
            page_pts = [(round(box['x'] + x * sc), round(box['y'] + y * sc)) for (x, y) in coords]
            meta.update({"scale": sc, "page_pts": page_pts})
            self.log.log(f"captcha advanced: coords {coords} -> page {page_pts} (box={box}, nat={nat}, scale={sc:.3f})")
            self.log.event("captcha_advanced_points", coords=coords, page_pts=page_pts, scale=sc)
            # visual markers on the page BEFORE clicking
            try:
                await page.evaluate(
                    "(pts) => { pts.forEach(([x, y], i) => {"
                    " const e = document.createElement('div');"
                    " e.style.cssText = 'position:fixed;left:' + x + 'px;top:' + y + 'px;width:26px;height:26px;'"
                    " + 'margin:-13px 0 0 -13px;border:2px solid red;border-radius:50%;z-index:2147483647;pointer-events:none;'"
                    " + 'font:bold 12px monospace;color:red;text-align:center;line-height:26px;';"
                    " e.textContent = String(i + 1); document.body.appendChild(e); }); }", page_pts)
                (art / f"{ts}_adv_marked.png").write_bytes(await page.screenshot())
            except Exception as e:  # noqa: BLE001
                self.log.log(f"captcha advanced: marker inject failed {e!r}")
            for (px, py) in page_pts:
                await page.mouse.move(px - 25, py - 15, steps=8)
                await page.wait_for_timeout(250)
                await page.mouse.move(px, py, steps=5)
                await page.wait_for_timeout(200)
                await page.mouse.click(px, py)
                await page.wait_for_timeout(700)
            try:
                (art / f"{ts}_adv_clicked.png").write_bytes(await page.screenshot())
            except Exception:
                pass
            try:
                await page.get_by_text('Отправить', exact=False).first.click(timeout=5000)
            except Exception as e:  # noqa: BLE001
                self.log.log(f"captcha advanced: submit click failed {e!r}")
            await page.wait_for_timeout(6000)
            try:
                (art / f"{ts}_adv_after_submit.png").write_bytes(await page.screenshot())
            except Exception:
                pass
            still = await page.evaluate(
                "() => !!document.querySelector('.CheckboxCaptcha, .AdvancedCaptcha, #captcha, [id*=captcha i]')")
            meta["solved"] = not still
            (art / f"{ts}_adv.json").write_text(_json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
            self.log.log(f"captcha advanced: {'SOLVED' if not still else 'NOT solved'} (artifacts {ts}_adv_*)")
            self.log.event("captcha_advanced_result", solved=not still, coords=coords, page_pts=page_pts)
            return not still
        except Exception as e:  # noqa: BLE001
            self.log.log(f"captcha advanced solve failed: {e!r}")
            self.log.event("captcha_advanced_result", solved=False, error=repr(e))
            return False

    # -- Anti-Captcha (antigate.com): image text ---------------------------
    async def anticaptcha_text(self, image_b64: str) -> str:
        if not ANTICAPTCHA_KEY:
            raise RuntimeError("ANTICAPTCHA_KEY is not set")
        host = ANTICAPTCHA_HOST.rstrip("/")
        resp = await _post_async(f"{host}/in.php", {
            "key": ANTICAPTCHA_KEY, "method": "base64", "body": image_b64, "language": "ru",
        })
        if not resp.startswith("OK|"):
            raise RuntimeError(f"anticaptcha error: {resp[:200]}")
        task_id = resp.split("|", 1)[1]
        deadline = time.time() + 120
        while time.time() < deadline:
            await asyncio.sleep(5)
            res = await _get_async(
                f"{host}/res.php?" + urllib.parse.urlencode(
                    {"key": ANTICAPTCHA_KEY, "action": "get", "id": task_id}))
            if "CAPCHA_NOT_READY" in res:
                continue
            if res.startswith("OK|"):
                text = res.split("|", 1)[1]
                self.log.log(f"anticaptcha answer: {text!r}")
                return text
            raise RuntimeError(f"anticaptcha solve failed: {res[:200]}")
        raise TimeoutError("anticaptcha: timeout")

    # -- artifacts (for checking the coordinate mapping) ------------------
    def _art_dir(self) -> Path:
        d = Path(LOGS_DIR) / "captcha"
        d.mkdir(parents=True, exist_ok=True)
        return d

    async def _dump_artifacts(self, page, tag: str, img_b64: str, meta: dict, page_pts: list) -> None:
        try:
            d = self._art_dir()
            ts = _dt.datetime.now().strftime("%H%M%S")
            base = d / f"{ts}_{tag}"
            base.with_suffix(".png").write_bytes(base64.b64decode(img_b64))
            base.with_name(base.name + "_page.png").write_bytes(await page.screenshot())
            try:
                await page.evaluate(
                    "(pts) => { for (const [x, y] of pts) {"
                    " const e = document.createElement('div');"
                    " e.style.cssText = 'position:fixed;left:' + x + 'px;top:' + y + 'px;width:16px;height:16px;"
                    "margin:-8px 0 0 -8px;border:2px solid red;border-radius:50%;z-index:2147483647;pointer-events:none;';"
                    " document.body.appendChild(e); } }", page_pts)
                base.with_name(base.name + "_marked.png").write_bytes(await page.screenshot())
            except Exception:
                pass
            (base.with_suffix(".json")).write_text(_json.dumps({**meta, "page_pts": page_pts,
                                                              "dry_run": CAPTCHA_DRY_RUN},
                                                             ensure_ascii=False, indent=2), encoding="utf-8")
            self.log.log(f"captcha artifacts: {base.name}.* (dry_run={CAPTCHA_DRY_RUN})")
        except Exception as e:  # noqa: BLE001
            self.log.log(f"captcha artifacts dump failed: {e!r}")

    # -- full page capture on captcha (to study the real markup) -----------
    async def dump_page(self, page, tag: str = "captcha") -> None:
        """Save screenshot + HTML + a DOM summary of the captcha page. Never raises."""
        try:
            d = self._art_dir()
            ts = _dt.datetime.now().strftime("%H%M%S")
            base = d / f"{ts}_{tag}"
            try:
                (base.with_name(base.name + "_page.png")).write_bytes(await page.screenshot(full_page=True, timeout=15000))
            except Exception:
                (base.with_name(base.name + "_page.png")).write_bytes(await page.screenshot(timeout=15000))
            try:
                (base.with_name(base.name + "_page.html")).write_text(await page.content(), encoding="utf-8")
            except Exception as e:  # noqa: BLE001
                self.log.log(f"captcha html dump failed: {e!r}")
            info = await page.evaluate("""() => ({
                title: document.title, url: location.href,
                body: (document.body && document.body.innerText || '').slice(0, 2000),
                hasCheckboxBtn: !!document.querySelector('button.CheckboxCaptcha-Button'),
                hasCheckbox: !!document.querySelector('.CheckboxCaptcha-Checkbox'),
                imgs: [...document.querySelectorAll('img')].slice(0, 12).map(i => [i.alt, (i.src || '').slice(0, 100), i.width, i.height]),
                buttons: [...document.querySelectorAll('button, [role=button]')].slice(0, 12).map(b => [String(b.className).slice(0, 80), (b.innerText || '').slice(0, 60)]),
                inputs: [...document.querySelectorAll('input')].slice(0, 12).map(i => [String(i.className).slice(0, 60), i.name, i.type]),
                captchaish: [...document.querySelectorAll('[class*=aptcha], [id*=aptcha]')].slice(0, 15).map(e => [e.tagName, String(e.className).slice(0, 80), e.id]),
            })""")
            (base.with_suffix(".json")).write_text(_json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")
            self.log.log(f"captcha page dumped: {base.name}_page.png / .html / .json (body: {str(info.get('body',''))[:120]!r})")
        except Exception as e:  # noqa: BLE001
            self.log.log(f"captcha page dump failed: {e!r}")

    # -- Yandex SmartCaptcha checkbox (the usual showcaptcha page) -----------
    async def click_checkbox(self, page) -> bool:
        """Click the 'Я не робот' checkbox like a human and wait. True if the captcha went away."""
        js_has = ("() => !!document.querySelector("
                  "'.CheckboxCaptcha, .AdvancedCaptcha, #captcha, [id*=captcha i]')")
        try:
            sel = None
            for cand in ("input.CheckboxCaptcha-Button", ".CheckboxCaptcha-Checkbox",
                         ".CheckboxCaptcha-Anchor", "button.CheckboxCaptcha-Button"):
                loc = page.locator(cand)
                if await loc.count() > 0:
                    sel = cand
                    break
            if sel is None:
                self.log.log("captcha: no checkbox element found")
                return False
            el = page.locator(sel).first
            try:
                box = await el.bounding_box()
            except Exception:
                box = None
            self.log.log(f"captcha: clicking checkbox ({sel}, box={box})")
            if box and box.get("width", 0) > 0:
                cx = box["x"] + box["width"] / 2 + 1
                cy = box["y"] + box["height"] / 2 + 1
                await page.mouse.move(cx - 40, cy - 20, steps=10)
                await page.wait_for_timeout(300)
                await page.mouse.move(cx, cy, steps=8)
                await page.wait_for_timeout(200)
                await page.mouse.click(cx, cy)
            else:
                await el.click(timeout=5000)
            # Виджет после клика может долго «думать» (спиннер вместо галочки): до минуты.
            # Каждые 2 с проверяем: 1) капча ушла -> решение; 2) появилась AdvancedCaptcha
            # («Нажмите в таком порядке») -> выходим, чтобы check_captcha передал её в solve_advanced.
            js_adv = "() => !!document.querySelector('.AdvancedCaptcha, .advanced-captcha-form')"
            waited = 0
            while waited < CHECKBOX_WAIT_SEC:
                await page.wait_for_timeout(2000)
                waited += 2
                if not await page.evaluate(js_has):
                    self.log.log(f"captcha: checkbox passed after {waited}s")
                    return True
                try:
                    if await page.evaluate(js_adv):
                        self.log.log(f"captcha: AdvancedCaptcha appeared after {waited}s -> rucaptcha")
                        return False
                except Exception:
                    pass
            self.log.log(f"captcha: still present after checkbox click (+{waited}s)")
            return False
        except Exception as e:  # noqa: BLE001
            self.log.log(f"captcha checkbox click failed: {e!r}")
            return False

    # -- page-level flow ---------------------------------------------------
    async def solve(self, page) -> bool:
        """Try to get rid of the Yandex captcha on `page`. Returns True if solved."""
        for attempt in range(1, CAPTCHA_MAX_ATTEMPTS + 1):
            try:
                # 1) checkbox
                cb = page.locator("button.CheckboxCaptcha-Button")
                if await cb.count() > 0:
                    box = page.locator(".CheckboxCaptcha-Checkbox")
                    if await box.count() > 0:
                        await box.first.click(timeout=8000)
                    else:
                        await cb.first.click(timeout=8000)
                    self.log.log("captcha: clicked checkbox")
                    await page.wait_for_timeout(5000)
                # 2) image / click task
                img = page.locator('img[alt="Задание с картинкой"]')
                if await img.count() > 0:
                    body_text = await page.evaluate("() => document.body.innerText.slice(0, 4000)")
                    shot = await img.first.screenshot(timeout=10000)
                    b64 = base64.b64encode(shot).decode()
                    if "таком порядке" in body_text:
                        instr = " ".join(body_text.split())[:500]
                        coords = await self.rucaptcha_click(b64, instr)
                        box = await img.first.bounding_box()
                        nat = await img.first.evaluate("(e) => [e.naturalWidth, e.naturalHeight]")
                        page_pts = []
                        sc = None
                        if box and nat and nat[0]:
                            sc = box["width"] / float(nat[0])
                            page_pts = [(round(box["x"] + x * sc), round(box["y"] + y * sc)) for (x, y) in coords]
                        await self._dump_artifacts(page, "click", b64, {
                            "url": page.url, "coords": coords, "box": box, "natural": nat, "scale": sc,
                        }, page_pts)
                        if CAPTCHA_DRY_RUN:
                            self.log.log(f"captcha DRY-RUN: coords {coords} -> page pts {page_pts} (not clicking)")
                            return False
                        if page_pts:
                            for (px, py) in page_pts:
                                await page.mouse.move(px, py, steps=8)
                                await page.wait_for_timeout(300)
                                await page.mouse.click(px, py)
                                await page.wait_for_timeout(600)
                            try:
                                await page.get_by_text("Отправить", exact=False).first.click(timeout=5000)
                            except Exception:
                                pass
                    else:
                        view = page.locator(".AdvancedCaptcha-View")
                        if await view.count() > 0:
                            shot = await view.first.screenshot(timeout=10000)
                            b64 = base64.b64encode(shot).decode()
                        text = await self.anticaptcha_text(b64)
                        inp = page.locator(".Textinput-Control")
                        if await inp.count() > 0:
                            await inp.first.click()
                            await page.keyboard.type(text, delay=80)
                            await page.keyboard.press("Enter")
                    await page.wait_for_timeout(5000)
                elif await cb.count() == 0:
                    # no visible captcha widgets -> assume solved
                    return True
            except Exception as e:  # noqa: BLE001
                self.log.log(f"captcha attempt {attempt} failed: {e!r}")
            # still captcha?
            still = await page.evaluate(
                "() => !!document.querySelector('.CheckboxCaptcha, .AdvancedCaptcha, #captcha, [id*=captcha i]')")
            if not still:
                self.log.log(f"captcha solved (attempt {attempt})")
                return True
        return False
