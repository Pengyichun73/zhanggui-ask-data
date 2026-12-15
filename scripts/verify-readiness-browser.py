"""仅验收隔离合成组件，拒绝所有业务、外网及文件原件请求。"""

import asyncio
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import threading

from playwright.async_api import async_playwright


async def verify():
    root = Path(__file__).resolve().parents[1]
    assets = root / '.deploy/readiness-browser/dist'
    if not (assets / 'readiness-isolated.html').is_file():
        raise RuntimeError('请先运行 node scripts/build-readiness-browser.mjs')
    server = ThreadingHTTPServer(('127.0.0.1', 0), partial(SimpleHTTPRequestHandler, directory=str(assets)))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    address = f'http://127.0.0.1:{server.server_port}'
    report = {'scope': 'isolated real Vue components, synthetic content', 'viewports': [], 'pdf_accessed': False}
    try:
        async with async_playwright() as playwright:
            browser = await playwright.chromium.launch(executable_path='C:/Program Files/Google/Chrome/Application/chrome.exe', headless=True)
            try:
                for width, height in [(1440, 900), (1280, 800), (760, 900), (390, 844)]:
                    page = await browser.new_page(viewport={'width': width, 'height': height})
                    failures = []
                    page.on('pageerror', lambda error: failures.append(str(error)))

                    async def restrict(route):
                        url = route.request.url
                        if not url.startswith(address + '/') or any(part in url for part in ['/api/', '/media/', '.pdf', '/original']):
                            await route.abort()
                        else:
                            await route.continue_()

                    await page.route('**/*', restrict)
                    await page.goto(address + '/readiness-isolated.html')
                    await page.locator('#start').click()
                    await page.wait_for_function("document.querySelector('.answer-text')?.textContent.length > 15")
                    await page.locator('#stop').click()
                    frozen = await page.locator('.answer-text').inner_text()
                    await page.locator('#late').click()
                    await page.wait_for_timeout(220)
                    assert await page.locator('.answer-text').inner_text() == frozen
                    await page.locator('#reset').click()
                    assert await page.locator('.answer-text').inner_text() == ''
                    chips = page.locator('.citation-chip')
                    assert await chips.count() == 4
                    rectangles = await chips.evaluate_all('(nodes)=>nodes.map(node=>({x:node.getBoundingClientRect().x,y:node.getBoundingClientRect().y,width:node.getBoundingClientRect().width,height:node.getBoundingClientRect().height}))')
                    assert len({round(row['y']) for row in rectangles}) == 1
                    assert all(24 <= row['width'] <= 64 and row['height'] >= 40 for row in rectangles)
                    await chips.nth(1).click()
                    assert await chips.nth(1).get_attribute('aria-pressed') == 'true'
                    await page.locator('.decision-summary summary').click()
                    assert '合成首段超时' in await page.locator('.decision-summary').inner_text()
                    await chips.first.focus()
                    await page.keyboard.press('Tab')
                    focus = await page.evaluate('({width:getComputedStyle(document.activeElement).outlineWidth,style:getComputedStyle(document.activeElement).outlineStyle})')
                    assert focus['style'] == 'solid' and float(focus['width'].removesuffix('px')) >= 2
                    await page.emulate_media(reduced_motion='reduce')
                    await page.locator('#start').click()
                    await page.wait_for_function("document.querySelector('.answer-text')?.textContent.length > 0")
                    assert await page.evaluate('document.documentElement.scrollWidth <= innerWidth')
                    assert not failures, failures
                    await page.locator('#save-plan').click()
                    await page.reload()
                    await page.locator('#restore-plan').click()
                    assert await page.locator('#restored-plan').inner_text() == '合成浏览器选型 · 合成规格待核对'
                    await page.screenshot(path=str(root / f'.deploy/readiness-browser/{width}.png'), full_page=True)
                    report['viewports'].append({'width': width, 'height': height, 'horizontal_overflow': False,
                        'freeze_and_clear': 'passed', 'citation_row': 'passed', 'decision_summary': 'passed',
                        'reduced_motion': 'passed', 'keyboard_focus': 'passed', 'plan_reload': 'passed',
                        'focus_observed': focus, 'page_errors': failures})
                    await page.close()
            finally:
                await browser.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)
    (root / '.deploy/readiness-browser/review.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf8')
    print(json.dumps(report, ensure_ascii=False))


if __name__ == '__main__':
    asyncio.run(verify())
