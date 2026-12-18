"""Search scenario: ya.ru -> query -> SERP -> clicks (probabilistic) -> WALK over target domain.

Python port of the loop in MyScript.php (main loop over $search).
"""
from __future__ import annotations

import asyncio
import random
from typing import Iterable
from urllib.parse import urlparse

from .captcha import CaptchaSolver
from .config import Config, Task
from .logs import Logger
from .settings import (MAX_PAGES, CLICK_BUDGET, WALK_SLEEP_SEC, SEARCH_URL, WALK_TARGET_CLICK,
                       WALK_DWELL_MIN, WALK_DWELL_MAX,
                       GOTO_TIMEOUT_MS, NAV_TIMEOUT_MS, SEARCH_INPUT_TIMEOUT_MS, SERP_READY_TIMEOUT_MS,
                       LOAD_STATE_TIMEOUT_MS, NETWORK_IDLE_TIMEOUT_MS)

SEARCH_INPUT_SELECTORS = 'input[name="text"], textarea[name="text"], #text'

EXCLUDE_MARKS = ("yandex", "ya.cc", "bing.com", "google.ru", "google.com", "huawei.com",
                 "apple.com", "go.mail.ru")

CAPTCHA_SELECTORS = ".CheckboxCaptcha, .AdvancedCaptcha, #captcha, [id*=captcha i]"

# классификация страницы в дампе (заголовок + текст страницы, регистр не важен)
PAGE_KIND_PATTERNS = (
    ("yandex_browser_promo", ("Яндекс Браузер", "Скачать Яндекс", "Установить Яндекс", "браузер для доступа",
                              "Скачать браузер")),
    ("set_default_search", ("по умолчанию", "сделать Яндекс поиском", "использовать Яндекс")),
    ("smartcaptcha", ("Вы не робот", "SmartCaptcha", "Подтвердите, что вы не робот", "нажмите в таком порядке")),
    ("sms_confirm", ("код из СМС", "Подтвердите номер", "введите код из")),
    ("access_limited", ("Доступ ограничен", "Запросы с вашего устройства", "попробуйте позже")),
    ("antibot_wait", ("Подождите", "Проверяем браузер", "Идёт проверка", "Идет проверка")),
)
SERP_SELECTORS = "#search-result, .serp-item, li.serp-item, [class*=serp]"

# «шторка» Яндекса поверх выдачи (splashscreen-system): «Часть сайтов недоступна» /
# «Скачайте Яндекс Браузер для доступа к российским сайтам». Показывается поверх (иногда в shadow DOM).
CURTAIN_RX = r"Часть сайтов недоступна|Скачайте Яндекс Браузер|российским сайтам"

CURTAIN_DETECT_JS = r"""() => {
  const RX = /Часть сайтов недоступна|Скачайте Яндекс Браузер|российским сайтам/i;
  const out = [];
  const visit = (root, depth) => {
    if (!root || depth > 8) return;
    let w;
    try { w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT); } catch (e) { return; }
    let n;
    while ((n = w.nextNode())) {
      const p = n.parentElement;
      if (!p) continue;
      const tag = (p.tagName || '').toUpperCase();
      if (tag === 'SCRIPT' || tag === 'STYLE' || tag === 'NOSCRIPT' || tag === 'TEMPLATE') continue;
      const t = (n.nodeValue || '').trim();
      if (!t || !RX.test(t)) continue;
      let r = null;
      try { r = p.getBoundingClientRect(); } catch (e) {}
      if (r && r.width > 0 && r.height > 0) out.push(t.slice(0, 160));
    }
    let els = [];
    try { els = root.querySelectorAll('*'); } catch (e) {}
    for (const el of els) { if (el.shadowRoot) visit(el.shadowRoot, depth + 1); }
  };
  try { visit(document.body, 0); } catch (e) {}
  return {found: out.length > 0, count: out.length, sample: out.slice(0, 3).join(' | ')};
}"""

CURTAIN_HIDE_JS = r"""() => {
  const RX = /Часть сайтов недоступна|Скачайте Яндекс Браузер|российским сайтам/i;
  let hidden = 0;
  const seen = new Set();
  const visit = (root, depth) => {
    if (!root || depth > 8) return;
    let w;
    try { w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT); } catch (e) { return; }
    let n;
    while ((n = w.nextNode())) {
      const p = n.parentElement;
      if (!p) continue;
      const t = (n.nodeValue || '').trim();
      if (!t || !RX.test(t)) continue;
      let cur = p;
      for (let i = 0; i < 14 && cur; i++) {
        if (seen.has(cur)) break;
        let cs = null, rect = null;
        try { cs = getComputedStyle(cur); rect = cur.getBoundingClientRect(); } catch (e) {}
        if (cs && rect && (cs.position === 'fixed' || cs.position === 'absolute') &&
            rect.width * rect.height > window.innerWidth * window.innerHeight * 0.25) {
          cur.style.setProperty('display', 'none', 'important');
          seen.add(cur); hidden += 1;
          break;
        }
        cur = cur.parentElement || (cur.getRootNode && cur.getRootNode().host) || null;
      }
    }
    let els = [];
    try { els = root.querySelectorAll('*'); } catch (e) {}
    for (const el of els) { if (el.shadowRoot) visit(el.shadowRoot, depth + 1); }
  };
  try { visit(document.body, 0); } catch (e) {}
  return hidden;
}"""


class CaptchaFound(Exception):
    """Raised when a Yandex captcha is on the page (solver is a TODO)."""


class SearchFailed(Exception):
    """Raised when after typing the query the URL did not change to /search/ (popup? input?) ."""


def _host_of(url: str) -> str:
    try:
        h = (urlparse(url).hostname or "").lower()
    except Exception:
        return ""
    return h[4:] if h.startswith("www.") else h


class Scenario:
    def __init__(self, cfg: Config, logger: Logger, rng: random.Random | None = None):
        self.cfg = cfg
        self.log = logger
        self.rng = rng or random.Random()
        self.captcha = CaptchaSolver(logger)

    # -- generic helpers --------------------------------------------------
    async def has_captcha(self, page) -> bool:
        try:
            return await page.evaluate(
                "(sel) => !!document.querySelector(sel)", CAPTCHA_SELECTORS)
        except Exception:
            return False

    async def check_captcha(self, page) -> None:
        """Captcha page: dump it, try the 'Я не робот' checkbox click; if still there — skip the task."""
        if not await self.has_captcha(page):
            return
        self.log.event("captcha", url=page.url)
        await self.captcha.dump_page(page, "captcha")
        ok = await self.captcha.click_checkbox(page)
        if ok:
            self.log.log("captcha passed by checkbox click")
            self.log.event("captcha_solved", url=page.url, by="checkbox")
            await page.wait_for_timeout(1500)
            return
        try:
            await self.captcha.dump_page(page, "captcha_after")
        except Exception:
            pass
        # checkbox failed -> maybe an AdvancedCaptcha ("Нажмите в таком порядке") appeared: rucaptcha
        if await page.locator('.AdvancedCaptcha, .advanced-captcha-form').count() > 0:
            self.log.log("captcha: AdvancedCaptcha (click task) -> rucaptcha")
            ok2 = await self.captcha.solve_advanced(page)
            if ok2 and not await self.has_captcha(page):
                self.log.log("captcha passed by rucaptcha (advanced)")
                self.log.event("captcha_solved", url=page.url, by="rucaptcha")
                await page.wait_for_timeout(1500)
                return
            self.log.log("captcha advanced NOT solved; skipping task")
        else:
            self.log.log("captcha NOT passed; skipping task")
        raise CaptchaFound(page.url)

    async def open_search(self, page, phrase: str | None = None) -> None:
        # 1) DOM готов
        await page.goto(SEARCH_URL, wait_until="domcontentloaded", timeout=GOTO_TIMEOUT_MS)
        # 2) полная загрузка (событие load) — мягко: на 4G может не успеть, но идём дальше
        try:
            await page.wait_for_load_state("load", timeout=LOAD_STATE_TIMEOUT_MS)
        except Exception:
            self.log.log("open_search: load event not reached in time (slow proxy?)")
        # 3) главный признак готовности: поле поиска отрисовано и видимо (React-приложение),
        #    иначе Enter уходит в пустоту -> search_failed
        try:
            await page.wait_for_selector(SEARCH_INPUT_SELECTORS, state="visible",
                                         timeout=SEARCH_INPUT_TIMEOUT_MS)
        except Exception:
            self.log.log("search input did not appear after open_search (slow proxy?)")
            await self.dump_page_state(page, "home_not_ready", phrase=phrase,
                                       reason="search input not visible after goto ya.ru")
        # 4) сеть успокоилась — best-effort: у Яндекса всегда есть фоновые бeконы,
        #    поэтому networkidle не обязателен (только если быстро наступит)
        try:
            await page.wait_for_load_state("networkidle", timeout=NETWORK_IDLE_TIMEOUT_MS)
        except Exception:
            pass
        await page.wait_for_timeout(2000 + self.rng.randint(0, 2000))

    async def detect_promo_curtain(self, page) -> dict:
        """Есть ли на странице видимая «шторка» Яндекса про Яндекс Браузер. Не бросает."""
        try:
            return await page.evaluate(CURTAIN_DETECT_JS)
        except Exception:
            return {"found": False}

    async def close_promo_curtain(self, page, where: str = "") -> bool:
        """Закрыть рекламную «шторку» Яндекса («Часть сайтов недоступна / Скачайте Яндекс Браузер»).

        Порядок: Escape -> кнопки «Нет, спасибо» / «Закрыть» / «Ок» -> скрыть оверлей через JS.
        Возвращает True, если шторка была и её удалось убрать. Никогда не бросает.
        """
        try:
            info = await self.detect_promo_curtain(page)
        except Exception:
            return False
        if not info.get("found"):
            return False
        self.log.log(f"promo curtain ({where}): {info.get('sample')!r} — закрываем")
        self.log.event("promo_curtain", where=where, action="detected",
                       sample=info.get("sample"), url=page.url)
        await self.dump_page_state(page, "promo_curtain", reason=f"curtain detected ({where})")
        for _attempt in range(3):
            # 1) Escape
            try:
                await page.keyboard.press("Escape")
                await page.wait_for_timeout(500)
            except Exception:
                pass
            if not (await self.detect_promo_curtain(page)).get("found"):
                self.log.log("promo curtain closed (Escape)")
                self.log.event("promo_curtain", where=where, action="closed_by_escape", url=page.url)
                return True
            # 2) кнопки закрытия (Playwright пробивает open shadow DOM)
            clicked = None
            for name in ("Нет, спасибо", "Закрыть", "Закрыть окно", "Close", "Ок"):
                try:
                    loc = page.get_by_role("button", name=name)
                    if await loc.count() > 0:
                        el = loc.first
                        if await el.is_visible():
                            await el.click(timeout=3000)
                            clicked = name
                            break
                except Exception:
                    continue
            if clicked:
                await page.wait_for_timeout(700)
                self.log.log(f"promo curtain: clicked button {clicked!r}")
                if not (await self.detect_promo_curtain(page)).get("found"):
                    self.log.log(f"promo curtain closed (button {clicked!r})")
                    self.log.event("promo_curtain", where=where,
                                   action=f"closed_by_button:{clicked}", url=page.url)
                    return True
            # 3) жёстко: скрыть оверлей через JS (display:none у fixed/absolute-родителя с текстом)
            try:
                hidden = await page.evaluate(CURTAIN_HIDE_JS)
            except Exception:
                hidden = 0
            if hidden:
                await page.wait_for_timeout(300)
                self.log.log(f"promo curtain: hidden by JS ({hidden} node(s))")
                if not (await self.detect_promo_curtain(page)).get("found"):
                    self.log.log("promo curtain closed (JS hide)")
                    self.log.event("promo_curtain", where=where, action="closed_by_js", url=page.url)
                    return True
            await page.wait_for_timeout(400)
        self.log.log("promo curtain NOT closed")
        self.log.event("promo_curtain", where=where, action="not_closed", url=page.url)
        return False

    async def dump_page_state(self, page, tag: str, phrase: str | None = None,
                              reason: str | None = None, extra: dict | None = None) -> None:
        """Подробный дамп страницы на скипе/ошибке: PNG (full page) + HTML + JSON.

        JSON: url, title, kind (классификация — промо Яндекса/капча/пустая и т.п.),
        первые 1500 символов текста, счётчики SERP-блоков, инпутов, наличие поля поиска.
        Никогда не бросает.
        """
        try:
            from pathlib import Path
            import datetime as _dt
            import json as _json
            from .settings import LOGS_DIR
            d = Path(LOGS_DIR) / tag
            d.mkdir(parents=True, exist_ok=True)
            base = d / f"{_dt.datetime.now().strftime('%H%M%S')}_{tag}"
            try:
                base.with_suffix(".png").write_bytes(await page.screenshot(full_page=True, timeout=20000))
            except Exception:
                try:
                    base.with_suffix(".png").write_bytes(await page.screenshot(timeout=20000))
                except Exception:
                    pass
            try:
                base.with_suffix(".html").write_text(await page.content(), encoding="utf-8")
            except Exception:
                pass
            info = {}
            try:
                info = await page.evaluate(
                    """() => {
                      const el = document.querySelector('input[name="text"], textarea[name="text"], #text');
                      return {
                        url: location.href, title: document.title,
                        body: ((document.body && document.body.innerText) || '').slice(0, 1500),
                        serpItems: document.querySelectorAll('.serp-item, li.serp-item, article, [class*=Organic]').length,
                        inputs: document.querySelectorAll('input, textarea').length,
                        searchInput: !!el, searchValue: (el && el.value) || '',
                        captchaish: document.querySelectorAll('[class*=aptcha], [id*=aptcha]').length,
                        htmlLen: (document.documentElement.outerHTML || '').length,
                        readyState: document.readyState,
                      };
                    }""")
            except Exception as e:  # noqa: BLE001
                info = {"evaluate_error": repr(e)}
            hay = (str(info.get("title") or "") + " " + str(info.get("body") or "")).lower()
            kinds = [k for k, pats in PAGE_KIND_PATTERNS if any(p.lower() in hay for p in pats)]
            if not kinds:
                kinds = ["empty_or_unknown" if not (info.get("body") or "").strip() else "yandex_other"]
            payload = {
                "ts": _dt.datetime.now().isoformat(timespec="seconds"),
                "tag": tag, "reason": reason, "phrase": phrase,
                "kind": kinds[0], "kinds": kinds,
                **(extra or {}), **info,
            }
            base.with_suffix(".json").write_text(_json.dumps(payload, ensure_ascii=False, indent=2),
                                                  encoding="utf-8")
            self.log.log(f"DUMP {tag}: kind={'+'.join(kinds)} url={info.get('url')!r} "
                         f"title={info.get('title')!r} serp={info.get('serpItems')} "
                         f"searchInput={info.get('searchInput')} value={info.get('searchValue')!r} "
                         f"readyState={info.get('readyState')} -> {base.name}.png/.html/.json")
            self.log.event("page_dump", tag=tag, reason=reason, phrase=phrase,
                           url=info.get("url"), title=info.get("title"), page_kind=kinds[0],
                           kinds=kinds, file=base.name)
        except Exception as e:  # noqa: BLE001
            self.log.log(f"{tag} page dump failed: {e!r}")

    async def type_query(self, page, phrase: str) -> None:
        # на медленном прокси поле может появиться с опозданием — подождать, а не падать сразу
        try:
            await page.wait_for_selector(SEARCH_INPUT_SELECTORS, timeout=SEARCH_INPUT_TIMEOUT_MS)
        except Exception:
            pass
        sel = None
        for cand in ('input[name="text"]', "textarea[name='text']", "#text"):
            try:
                if await page.locator(cand).count() > 0:
                    sel = cand
                    break
            except Exception:
                continue
        if sel is None:
            self.log.log(f"search input not found for phrase {phrase!r}")
            return
        el = page.locator(sel).first
        # поле может быть ещё не видимо/не активно (React дорисовался частично) — дождаться
        try:
            await el.wait_for(state="visible", timeout=SEARCH_INPUT_TIMEOUT_MS)
            await page.wait_for_function(
                """() => { const e = document.querySelector('input[name="text"], textarea[name="text"], #text');
                           return !!e && !e.disabled; }""",
                timeout=SEARCH_INPUT_TIMEOUT_MS)
        except Exception:
            self.log.log(f"search input not ready/visible for phrase {phrase!r} (continue anyway)")
        await el.click()
        await page.wait_for_timeout(300 + self.rng.randint(0, 700))
        # human-ish typing (Camoufox humanize also shapes keyboard timing)
        await el.type(phrase, delay=self.rng.randint(40, 110))
        await page.wait_for_timeout(400 + self.rng.randint(0, 500))
        await page.keyboard.press("Enter")
        try:
            # wait until real SERP blocks appear (0 hosts on page 1 was a symptom of not waiting)
            await page.wait_for_function(
                "() => document.querySelectorAll('li.serp-item, .serp-item, article, [class*=Organic]').length > 0",
                timeout=SERP_READY_TIMEOUT_MS)
        except Exception:
            await page.wait_for_timeout(4000)
        await page.wait_for_timeout(self.rng.randint(800, 2000))
        # the search must have navigated to a /search/ URL; if not — capture and fail fast
        if "/search" not in page.url:
            self.log.event("search_failed", phrase=phrase, url=page.url)
            self.log.log(f"SEARCH FAILED (url did not change to /search/): {page.url[:100]!r}")
            await self.dump_page_state(page, "searchfail", phrase=phrase,
                                       reason="url did not change to /search/")
            raise SearchFailed(page.url)

    # -- SERP -------------------------------------------------------------
    async def collect_links(self, page, target_host: str) -> list[tuple[str, str, bool]]:
        """[(host, url, is_ad)] in document order, like the DOMDocument walk in PHP."""
        raw = await page.evaluate(
            """() => {
              const isAd = (a) => {
                let el = a;
                for (let i = 0; i < 12 && el; i++, el = el.parentElement) {
                  const cls = (el.className && el.className.toString()) || '';
                  const dn = (el.getAttribute && el.getAttribute('data-fast-name')) || '';
                  if (/adv|promo|direct|sponsor/i.test(cls) || /adv|promo|direct/i.test(dn)) return true;
                  if (el.tagName === 'LI' || /serp-item/.test(cls)) break;
                }
                const t = (a.closest('li,article,div')?.innerText || '').slice(0, 40);
                return /\u0420\u0435\u043a\u043b\u0430\u043c\u0430|\u041f\u0440\u043e\u043c\u043e/.test(t);
              };
              return [...document.querySelectorAll('a[href]')].slice(0, 4000)
                .map(a => [a.href, (a.innerText || '').trim().slice(0, 120), isAd(a)]);
            }""")
        links: dict[str, tuple[str, bool]] = {}
        for row in raw or []:
            href, text = row[0], row[1]
            is_ad = bool(row[2]) if len(row) > 2 else False
            if not href or not href.startswith(("http://", "https://")):
                continue
            low = href.lower()
            if "yabs.yandex.ru/count" in low:
                continue
            if any(m in low for m in EXCLUDE_MARKS):
                continue
            if "установите яндекс" in (text or "").lower():
                continue
            host = _host_of(href)
            if not host:
                continue
            if host == "ya.ru" or host.endswith(".ya.ru"):
                continue
            if self.cfg.is_black(href):
                continue
            if host not in links:
                links[host] = (href, is_ad)
        return [(h, u, ad) for h, (u, ad) in links.items()]

    @staticmethod
    def _is_external(url: str) -> bool:
        """True if url is a real external site (not about:blank, not ya.ru/yandex)."""
        if not url or url.startswith("about:"):
            return False
        h = _host_of(url)
        if not h:
            return False
        return not (h == "ya.ru" or h.endswith(".ya.ru") or "yandex" in h)

    async def _click_link(self, session, page, url: str):
        """Click an anchor by href. Returns (page_or_None, new_tab).

        new_tab=True only when the click actually opened a new tab/window
        (the PHP `$browser->get_count()` check: `$after-$before==1`).
        """
        before = list(getattr(session.ctx, "pages", []) or [])
        before_url = page.url
        handle = await page.evaluate_handle(
            "(u) => [...document.querySelectorAll('a[href]')].find(a => a.href === u) "
            "|| [...document.querySelectorAll('a[href]')].find(a => a.getAttribute('href') === u)", url)
        el = handle.as_element()
        if el is None:
            self.log.log(f"no anchor for {url}")
            return None, False
        try:
            # 1) scroll to the element (like the PHP script: крутим до нужного места)
            try:
                await el.scroll_into_view_if_needed(timeout=4000)
            except Exception:
                await el.evaluate("(e) => e.scrollIntoView({block: 'center'})")
                await page.wait_for_timeout(400)
            box = await el.bounding_box()
            if box and box.get("width", 0) > 2 and box.get("height", 0) > 2:
                # 2) small wheel flick + mouse move to a random point inside the element + real mouse click
                await page.mouse.wheel(0, self.rng.randint(50, 200))
                await page.wait_for_timeout(self.rng.randint(200, 500))
                box = await el.bounding_box() or box
                tx = box["x"] + box["width"] * (0.3 + 0.4 * self.rng.random())
                ty = box["y"] + box["height"] * (0.3 + 0.4 * self.rng.random())
                await page.mouse.move(tx - self.rng.randint(20, 70), ty - self.rng.randint(10, 45), steps=10)
                await page.wait_for_timeout(self.rng.randint(120, 400))
                await page.mouse.move(tx, ty, steps=6)
                await page.wait_for_timeout(self.rng.randint(120, 400))
                await page.mouse.click(tx, ty)
            else:
                # element has no visible box: ElementHandle.click (real mouse events, scrolls by itself)
                await el.click(timeout=5000)
        except Exception as e:  # noqa: BLE001
            self.log.log(f"click main path failed: {e!r}; trying ElementHandle.click")
            try:
                await el.click(timeout=5000)
            except Exception as e2:  # noqa: BLE001
                self.log.log(f"click failed {url}: {e!r} / {e2!r}")
                return None, False
        await page.wait_for_timeout(3000 + self.rng.randint(0, 3000))
        pages = list(getattr(session.ctx, "pages", []) or [])
        new = [p for p in pages if p not in before]
        if new:
            p = new[-1]
            try:
                await p.wait_for_load_state("domcontentloaded", timeout=NAV_TIMEOUT_MS)
            except Exception:
                pass
            await p.wait_for_timeout(1000 + self.rng.randint(0, 1500))
            # the click must have REALLY opened an external site (not blank / not ya.ru)
            for _ in range(8):
                if self._is_external(p.url):
                    return p, True
                await p.wait_for_timeout(700)
            self.log.log(f"click opened nothing useful (new tab url={p.url[:80]!r})")
            try:
                await p.close()
            except Exception:
                pass
            return None, False
        # same-tab navigation?
        if page.url != before_url and self._is_external(page.url):
            return page, False
        self.log.log(f"click did not open anything (url stays {page.url[:80]!r})")
        return None, False

    async def _walk(self, session, page, host: str, task: Task):
        """WALK on the target domain: lookfor = rand(3,5) steps, random internal anchors.

        Total time on the target site is enforced to be WALK_DWELL_MIN..WALK_DWELL_MAX seconds
        (owner: up to a minute, maybe a couple).
        """
        import time as _time
        t0 = _time.monotonic()
        dwell = self.rng.uniform(WALK_DWELL_MIN, WALK_DWELL_MAX)
        lookfor = self.rng.randint(3, 5)
        self.log.log(f"WALK {page.url} lookfor={lookfor} dwell~{dwell:.0f}s")
        for q in range(1, lookfor + 1):
            # "masturbating mouse" from PHP: a couple of idle cursor moves with pauses
            try:
                await page.mouse.move(self.rng.randint(300, 520), self.rng.randint(200, 420), steps=12)
                await page.wait_for_timeout(self.rng.randint(700, 1500))
                await page.mouse.move(self.rng.randint(240, 460), self.rng.randint(120, 260), steps=12)
                await page.wait_for_timeout(self.rng.randint(700, 1500))
            except Exception:
                pass
            if q == lookfor:
                # target page anchor: PHP only logs its coordinates; click is a future option
                anchors = await page.evaluate(
                    "() => [...document.querySelectorAll('a[href]')].map(a => [a.href, a.offsetWidth, a.offsetHeight])")
                cand = [a for a in anchors if a[1] and a[2] and task.target and
                        a[0].split("#")[0].rstrip("/").endswith(task.target.rstrip("/") or "/")]
                self.log.log(f"X,Y,W,H,V of {task.target} is {cand[:3]}")
                if WALK_TARGET_CLICK and cand:
                    await self._click_link(session, page, cand[0][0])
                break
            # random visible anchor on the same host
            await self._random_internal_click(page, host)
            await page.wait_for_timeout(self.rng.randint(1000, 2500))
            # reading pause between steps
            await asyncio.sleep(self.rng.uniform(3, 10))
        # finish the dwell: scroll a bit and wait out the rest of the time on the site
        while True:
            left = dwell - (_time.monotonic() - t0)
            if left <= 0:
                break
            try:
                await page.mouse.wheel(self.rng.randint(200, 900))
            except Exception:
                pass
            await asyncio.sleep(min(left, self.rng.uniform(4, 12)))
        self.log.log(f"WALK done {page.url} dwell={_time.monotonic() - t0:.0f}s")

    async def _random_internal_click(self, page, host: str):
        got = await page.evaluate(
            "(h) => [...document.querySelectorAll('a[href]')].filter(a => a.offsetParent && a.offsetWidth > 4 && a.offsetHeight > 4 && a.href.startsWith('http'))"
            ".map(a => a.href).filter(u => { try { return new URL(u).hostname.replace(/^www\\./,'') === h; } catch(e){ return false; } }).slice(0, 200)", host)
        if not got:
            return
        url = self.rng.choice(got)
        handle = await page.evaluate_handle(
            "(u) => [...document.querySelectorAll('a[href]')].find(a => a.href === u)", url)
        el = handle.as_element()
        if el is None:
            return
        try:
            await el.scroll_into_view_if_needed(timeout=4000)
            await el.click(timeout=6000)
            await page.wait_for_load_state("domcontentloaded", timeout=NAV_TIMEOUT_MS)
            await page.wait_for_timeout(1000 + self.rng.randint(0, 2000))
        except Exception:
            pass

    async def next_serp_page(self, page, page_no: int) -> bool:
        """Go to SERP page `page_no` (2-based). Yandex uses ?p= page_no-1 (0-based)."""
        import re as _re
        from urllib.parse import urlsplit, parse_qsl, urlencode, urlunsplit
        # 1) click the pager anchor (number text + p= query param)
        try:
            handle = await page.evaluate_handle(
                "(n) => [...document.querySelectorAll('a[href]')].find(a => a.innerText.trim() === String(n) && /[?&]p=\\d/.test(a.href))",
                page_no)
            el = handle.as_element()
            if el is not None:
                await el.click(timeout=5000)
                await page.wait_for_timeout(3000 + self.rng.randint(0, 2000))
                self.log.log(f"next page -> {page.url}")
                return True
        except Exception:
            pass
        # 2) fallback: navigate to the same URL with p = page_no-1
        try:
            parts = urlsplit(page.url)
            q = dict(parse_qsl(parts.query))
            q["p"] = str(page_no - 1)
            url = urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(q), ""))
            await page.goto(url, wait_until="domcontentloaded", timeout=GOTO_TIMEOUT_MS)
            await page.wait_for_timeout(2000 + self.rng.randint(0, 2000))
            self.log.log(f"next page (goto) -> {page.url}")
            return True
        except Exception:
            return False

    # -- the task ---------------------------------------------------------
    async def run_task(self, session, page, task: Task) -> dict:
        """Returns stats dict. Raises CaptchaFound if a captcha appears."""
        self.log.log(f"Doing {task.phrase} => {task.domain}")
        await self.open_search(page, task.phrase)
        await self.close_promo_curtain(page, "home")
        await self.check_captcha(page)
        await self.type_query(page, task.phrase)
        await self.close_promo_curtain(page, "after search")
        await self.check_captcha(page)

        done = CLICK_BUDGET
        page_no = 1
        clicks = 0
        visited_target = False
        fail_clicks = 0
        while page_no <= MAX_PAGES and done > 0:
            await self.check_captcha(page)
            await self.close_promo_curtain(page, f"page {page_no}")
            links = await self.collect_links(page, task.domain)
            n_ads = sum(1 for ln in links if ln[2])
            self.log.log(f"page {page_no}: {len(links)} hosts (ads {n_ads}): " + ", ".join((h + ("[AD]" if ad else "")) for h, _, ad in links[:15]))
            if not links and page_no == 1:
                # пустая выдача / промо-страница Яндекса (браузер, поиск по умолчанию и т.п.) — в дамп
                await self.dump_page_state(page, "serp_empty", phrase=task.phrase,
                                           reason="page 1: 0 hosts")
            num = 1
            for host, url, is_ad in links:
                if host == task.domain:
                    click_no = clicks + 1  # PHP: $click started at 1, incremented on each opened competitor tab
                    is_top = (page_no == 1 and num <= 3)
                    self.log.log(f"TARGET {host} {'AD' if is_ad else 'ORGANIC'} {url}")
                    self.log.event('target_link', domain=host, url=url, ad=bool(is_ad), page=page_no)
                    if is_ad:
                        # ads of other sites are fine to click, but NOT our own ad
                        self.log.log(f"TARGET {host} AD — skip (own ad)")
                        self.log.event('target_ad_skipped', domain=host, url=url, page=page_no)
                        num += 1
                        continue
                    self.log.log(f"TARGET {host} click#={click_no} page={page_no} pos={num} top={is_top}")
                    self.log.event('target_click', domain=host, url=url, page=page_no, pos=num,
                                   click_no=click_no, top=is_top)
                    if click_no == 1 and not is_top:
                        self.log.log(f"ALARM click#=1 at our site deep in SERP (page={page_no}, pos={num}) — no competitor tab opened before")
                        self.log.event('alarm_first_click', domain=host, url=url, page=page_no, pos=num)
                    tgt, _new = await self._click_link(session, page, url)
                    if tgt is None:
                        fail_clicks += 1
                        if fail_clicks >= 2:
                            if await self.close_promo_curtain(page, f"after {fail_clicks} failed clicks"):
                                fail_clicks = 0
                        num += 1
                        continue
                    visited_target = True
                    await self._walk(session, tgt, host, task)
                    await self.close_others(session, page)
                else:
                    if self.cfg.is_dont_touch(url):
                        num += 1
                        continue
                    p = ((10 - num) / 10) / page_no
                    rv = self.rng.random()
                    if rv < p or done < 5:
                        ext, new_tab = await self._click_link(session, page, url)
                        if ext is None:
                            fail_clicks += 1
                            if fail_clicks >= 2:
                                if await self.close_promo_curtain(page, f"after {fail_clicks} failed clicks"):
                                    fail_clicks = 0
                        if ext is not None:
                            # any successful competitor click counts (new tab or same tab)
                            fail_clicks = 0
                            clicks += 1
                            kind = "new-tab" if new_tab else "same-tab"
                            opened_host = _host_of(ext.url) or "?"
                            self.log.log(f"competitor click#{clicks}: {host} -> opened {opened_host} (page={page_no}, pos={num}, {kind})")
                            self.log.event('competitor_click', n=clicks, host=host, url=url,
                                           page=page_no, pos=num, new_tab=bool(new_tab),
                                           opened=ext.url)
                            if new_tab:
                                await asyncio.sleep(self.rng.randint(1, 30))
                            else:
                                # same-tab navigation -> go back to the SERP
                                try:
                                    await page.go_back(wait_until="domcontentloaded", timeout=NAV_TIMEOUT_MS)
                                    await page.wait_for_timeout(1500)
                                except Exception:
                                    pass
                            await self.close_others(session, page)
                    done -= 1
                num += 1
            if done > 0 and page_no < MAX_PAGES:
                if await self.next_serp_page(page, page_no + 1):
                    page_no += 1
                else:
                    break
            else:
                break
        await session.close_extra_pages(keep=page)
        self.log.log(f"task done: clicks={clicks} visited_target={visited_target} pages={page_no} click#{clicks + 1}")
        return {"clicks": clicks, "visited_target": visited_target, "pages": page_no,
                "click_no": clicks + 1}

    async def close_others(self, session, page) -> None:
        """Close every page/tab except `page` (the SERP tab). Robust against leaked popups."""
        pages = list(getattr(session.ctx, "pages", []) or [])
        closed = 0
        for p in pages:
            if p is page:
                continue
            try:
                await p.close()
                closed += 1
            except Exception:
                pass
        if closed:
            self.log.log(f"closed {closed} extra tab(s)")
