"""Scraper para páginas renderizadas con JavaScript usando Playwright."""
from __future__ import annotations
import asyncio
from playwright.async_api import async_playwright
from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn, TaskProgressColumn

from .models import PageResult, ScrapeConfig
from .parser import parse_html

console = Console()


async def scrape_dynamic(config: ScrapeConfig) -> list[PageResult]:
    """Scraping de páginas que requieren JavaScript (SPA, React, etc.)."""
    results: list[PageResult] = []
    semaphore = asyncio.Semaphore(config.max_concurrent)

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True)

        async def _fetch(url: str) -> PageResult | None:
            async with semaphore:
                page = await browser.new_page()
                try:
                    page.set_default_timeout(config.timeout * 1000)
                    resp = await page.goto(url, wait_until="networkidle")
                    status = resp.status if resp else 0

                    # Esperar a que el body tenga contenido
                    await page.wait_for_selector("body", state="attached", timeout=10000)

                    html = await page.content()
                    result = parse_html(html, url, config.selectors)
                    result.status_code = status
                    return result
                except Exception as exc:
                    console.print(f"[red]Error (browser)[/] {url}: {exc}")
                    return None
                finally:
                    await page.close()
                    if config.delay > 0:
                        await asyncio.sleep(config.delay)

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            BarColumn(),
            TaskProgressColumn(),
            console=console,
        ) as progress:
            task = progress.add_task("Scraping (browser)...", total=len(config.urls))
            tasks = [_fetch(u) for u in config.urls]

            for coro in asyncio.as_completed(tasks):
                result = await coro
                if result:
                    results.append(result)
                progress.advance(task)

        await browser.close()

    return results
