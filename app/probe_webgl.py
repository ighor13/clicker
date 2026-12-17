import asyncio
import json

from camoucat.async_api import AsyncCamoucat

JS = r"""
(() => {
  const out = {};
  try {
    const c = document.createElement('canvas');
    const gl = c.getContext('webgl');
    out.hasGl = !!gl;
    if (gl) {
      out.vendor = gl.getParameter(gl.VENDOR);
      out.renderer = gl.getParameter(gl.RENDERER);
      out.version = gl.getParameter(gl.VERSION);
      const ext = gl.getExtension('WEBGL_debug_renderer_info');
      out.unmaskedVendor = ext ? gl.getParameter(ext.UNMASKED_VENDOR_WEBGL) : null;
      out.unmaskedRenderer = ext ? gl.getParameter(ext.UNMASKED_RENDERER_WEBGL) : null;
    }
    const c2 = document.createElement('canvas');
    const gl2 = c2.getContext('webgl2');
    out.hasGl2 = !!gl2;
    if (gl2) {
      const e2 = gl2.getExtension('WEBGL_debug_renderer_info');
      out.gl2Renderer = e2 ? gl2.getParameter(e2.UNMASKED_RENDERER_WEBGL) : null;
    }
  } catch (e) { out.err = String(e); }
  return out;
})()
"""


async def main():
    async with AsyncCamoucat(
        os="windows", locale="ru-RU", humanize=True, headless=True,
        persistent_context=True, user_data_dir="/profiles/u1-firefox",
    ) as ctx:
        page = ctx.pages[0] if ctx.pages else await ctx.new_page()
        await page.goto("about:blank")
        print(json.dumps(await page.evaluate(JS), ensure_ascii=False))


asyncio.run(main())
