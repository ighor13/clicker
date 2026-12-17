#!/usr/bin/env python3
"""Smoke test: launch Camoucat (Firefox) or Camouwolf (Chromium) profile via proxy,
open ya.ru, dump fingerprint + cookies, repeat launch to check cookie persistence."""
import argparse
import asyncio
import json
import time

JS_FP = r"""
() => {
  const out = {};
  out.ua = navigator.userAgent;
  out.platform = navigator.platform;
  out.vendor = navigator.vendor || null;
  out.languages = navigator.languages;
  out.language = navigator.language;
  out.timezone = Intl.DateTimeFormat().resolvedOptions().timeZone;
  out.locale = Intl.DateTimeFormat().resolvedOptions().locale;
  out.screen = [screen.width, screen.height, screen.colorDepth, window.devicePixelRatio];
  out.window = [window.innerWidth, window.innerHeight];
  out.cores = navigator.hardwareConcurrency;
  out.memory = navigator.deviceMemory || null;
  out.uaData = navigator.userAgentData ? navigator.userAgentData.brands : null;
  try {
    const c = document.createElement('canvas');
    const gl = c.getContext('webgl') || c.getContext('experimental-webgl');
    const ext = gl && gl.getExtension('WEBGL_debug_renderer_info');
    out.webgl = gl ? {
      vendor: ext ? gl.getParameter(ext.UNMASKED_VENDOR_WEBGL) : null,
      renderer: ext ? gl.getParameter(ext.UNMASKED_RENDERER_WEBGL) : null
    } : null;
  } catch (e) { out.webgl_err = String(e); }
  out.title = document.title;
  out.hasCaptcha = !!document.querySelector('.CheckboxCaptcha, .AdvancedCaptcha, [id*=captcha i]');
  out.bodyLen = document.body ? document.body.innerText.length : 0;
  return out;
}
"""


async def gather(page, ctx):
    fp = await page.evaluate(JS_FP)
    cs = await ctx.cookies()
    doms = {}
    for c in cs:
        d = c.get("domain", "")
        doms[d] = doms.get(d, 0) + 1
    yx = sorted(c["name"] for c in cs if "yandex" in c.get("domain", ""))
    return fp, {"count": len(cs), "domains": doms, "yandex_names": yx}


async def run_once(engine, profile, proxy, url, wait_ms=4000, nav_timeout_ms=60000):
    if engine == "firefox":
        try:
            from camoucat.async_api import AsyncCamoucat as Launcher
        except ImportError:
            from camoucore.camoucat.async_api import AsyncCamoucat as Launcher
    else:
        try:
            from camouwolf.async_api import AsyncCamouwolf as Launcher
        except ImportError:
            from camoucore.camouwolf.async_api import AsyncCamouwolf as Launcher

    kwargs = dict(
        os="windows",
        locale="ru-RU",
        humanize=True,
        geoip=True,
        headless="virtual",  # Xvfb: needed for WebGL (headless=True → WebGL off)
        persistent_context=True,
        user_data_dir=profile,
    )
    if proxy:
        kwargs["proxy"] = {"server": proxy}

    ctx = await Launcher(**kwargs).__aenter__()
    try:
        if getattr(ctx, "pages", None):
            page = ctx.pages[0]
        else:
            page = await ctx.new_page()
        await page.goto(url, wait_until="domcontentloaded", timeout=nav_timeout_ms)
        await page.wait_for_timeout(wait_ms)
        fp, cs = await gather(page, ctx)
    finally:
        await ctx.close()
    return fp, cs


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--engine", choices=["firefox", "chromium"], required=True)
    ap.add_argument("--profile", required=True)
    ap.add_argument("--proxy", default="")
    ap.add_argument("--url", default="https://ya.ru/")
    ap.add_argument("--runs", type=int, default=2)
    a = ap.parse_args()

    out = {"engine": a.engine, "profile": a.profile, "proxy": a.proxy, "runs": []}
    for i in range(a.runs):
        t0 = time.time()
        try:
            fp, cs = await run_once(a.engine, a.profile, a.proxy, a.url)
            out["runs"].append({"i": i + 1, "sec": round(time.time() - t0, 1),
                                "fingerprint": fp, "cookies": cs})
        except Exception as e:  # noqa
            out["runs"].append({"i": i + 1, "sec": round(time.time() - t0, 1), "error": repr(e)})
            break
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
