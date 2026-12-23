"""Rend assets/icon.svg et assets/tray.svg en PNG (Chromium de Playwright) et écrit assets/icon.icns (entrées PNG)."""
import asyncio, struct, sys
from pathlib import Path
from playwright.async_api import async_playwright

A = Path(sys.argv[1])

async def render(page, svg: Path, size: int) -> bytes:
    await page.set_viewport_size({"width": size, "height": size})
    await page.set_content(f'<html><body style="margin:0;background:transparent">'
                           f'<img src="data:image/svg+xml;base64,{__import__("base64").b64encode(svg.read_bytes()).decode()}" '
                           f'style="width:{size}px;height:{size}px;display:block"></body></html>')
    await page.wait_for_timeout(50)
    return await page.screenshot(omit_background=True, clip={"x": 0, "y": 0, "width": size, "height": size})

async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch()
        page = await b.new_page()
        icns = []
        for code, size in [(b"ic07", 128), (b"ic08", 256), (b"ic09", 512), (b"ic10", 1024), (b"ic11", 32), (b"ic12", 64), (b"ic13", 256), (b"ic14", 512)]:
            data = await render(page, A / "icon.svg", size)
            icns.append(code + struct.pack(">I", len(data) + 8) + data)
            if size == 1024:
                (A / "icon.png").write_bytes(data)
        body = b"".join(icns)
        (A / "icon.icns").write_bytes(b"icns" + struct.pack(">I", len(body) + 8) + body)
        (A / "trayTemplate.png").write_bytes(await render(page, A / "tray.svg", 16))
        (A / "trayTemplate@2x.png").write_bytes(await render(page, A / "tray.svg", 32))
        await b.close()

asyncio.run(main())
