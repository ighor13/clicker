"""Browser session: persistent Camoucat (Firefox) / Camouwolf (Chromium) context with a fixed identity."""
from __future__ import annotations

import os
import random
from typing import Optional

from .profiles import ProfileManager


def _default_headless():
    """CLICKER_HEADLESS=headed -> real headed browser on $DISPLAY (VNC); default 'virtual' (Xvfb per launch)."""
    v = os.environ.get("CLICKER_HEADLESS", "virtual").strip().lower()
    if v in ("headed", "false", "0"):
        return False
    if v in ("headless", "true", "1"):
        return True
    return "virtual"


def _mods(engine: str):
    if engine == "firefox":
        from camoucore.camoucat import async_api, fingerprints  # type: ignore
    elif engine == "chromium":
        from camoucore.camouwolf import async_api, fingerprints  # type: ignore
    else:
        raise ValueError(f"unknown engine: {engine}")
    return async_api, fingerprints


def gen_fingerprint(engine: str) -> dict:
    """Draw a fingerprint once (to be stored in profile.json and reused on every launch)."""
    _, fpmod = _mods(engine)
    return fpmod.generate_fingerprint(os="windows")


class BrowserSession:
    """async with BrowserSession(profile, proxy_url) as s: await s.start(); page = await s.new_page() ..."""

    def __init__(self, profile: dict, profiles: ProfileManager, proxy: Optional[str] = None,
                 locale: str = "ru-RU", headless=None, humanize: bool = True):
        self.profile = profile
        self.engine = profile.get("engine", "firefox")
        self.profiles = profiles
        self.proxy = proxy or profile.get("proxy")
        self.locale = locale
        self.headless = _default_headless() if headless is None else headless
        self.humanize = humanize
        self.ctx = None
        self._async_api, _ = _mods(self.engine)

    async def start(self):
        Launcher = (self._async_api.AsyncCamoucat if self.engine == "firefox"
                    else self._async_api.AsyncCamouwolf)
        kwargs = dict(
            os="windows",
            locale=self.locale,
            humanize=self.humanize,
            geoip=True,
            headless=self.headless,
            persistent_context=True,
            user_data_dir=str(self.profiles.data_dir(self.profile["id"])),
            fingerprint=self.profile.get("fingerprint") or None,
            # прижимаем число ядер (navigator.hardwareConcurrency) к значению из отпечатка,
            # а не к числу vCPU хоста (на VM было 24 — для Windows-ноутбука палево)
            pin_cpu_cores=True,
        )
        if self.proxy:
            kwargs["proxy"] = {"server": self.proxy}
        self.ctx = await Launcher(**kwargs).__aenter__()
        return self.ctx

    async def stop(self):
        if self.ctx is not None:
            try:
                await self.ctx.close()
            finally:
                self.ctx = None

    async def __aenter__(self):
        await self.start()
        return self

    async def __aexit__(self, *exc):
        await self.stop()

    # -- page helpers -----------------------------------------------------
    async def new_page(self):
        ctx = self.ctx
        pages = getattr(ctx, "pages", None) or []
        page = pages[0] if pages else await ctx.new_page()
        return page

    async def close_extra_pages(self, keep=None) -> None:
        pages = list(getattr(self.ctx, "pages", []) or [])
        if not pages:
            return
        keep = keep or pages[0]
        for p in pages:
            if p is keep:
                continue
            try:
                await p.close()
            except Exception:
                pass
