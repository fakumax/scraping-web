"""Motor de scraping asíncrono con httpx."""
from __future__ import annotations
import asyncio
import ssl
from typing import AsyncIterator
import truststore
import httpx
from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn, TaskProgressColumn

from .models import PageResult, ScrapeConfig
from .parser import parse_html

console = Console()

DEFAULT_HEADERS = {
    "User-Agent": "ScrapKit/1.0 (research-bot; +https://github.com/scrapkit)",
    "Accept": "text/html,application/xhtml+xml",
    "Accept-Language": "es,en;q=0.9",
}


async def fetch_page(
    client: httpx.AsyncClient,
    url: str,
    selectors: dict[str, str],
    timeout: int = 30,
) -> PageResult:
    """Descarga y parsea una URL."""
    resp = await client.get(url, timeout=timeout, follow_redirects=True)
    resp.raise_for_status()
    result = parse_html(resp.text, str(resp.url), selectors)
    result.status_code = resp.status_code
    return result


async def scrape_static(config: ScrapeConfig) -> list[PageResult]:
    """Scraping estático (sin JS) con httpx + HTTP/2."""
    headers = {**DEFAULT_HEADERS, **config.headers}
    results: list[PageResult] = []
    semaphore = asyncio.Semaphore(config.max_concurrent)

    async def _fetch(client: httpx.AsyncClient, url: str) -> PageResult | None:
        async with semaphore:
            try:
                result = await fetch_page(client, url, config.selectors, config.timeout)
                return result
            except httpx.HTTPStatusError as exc:
                console.print(f"[red]HTTP {exc.response.status_code}[/] → {url}")
                return None
            except Exception as exc:
                console.print(f"[red]Error[/] {url}: {exc}")
                return None
            finally:
                if config.delay > 0:
                    await asyncio.sleep(config.delay)

    ssl_ctx = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    async with httpx.AsyncClient(http2=True, headers=headers, verify=ssl_ctx) as client:
        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            BarColumn(),
            TaskProgressColumn(),
            console=console,
        ) as progress:
            task = progress.add_task("Scraping...", total=len(config.urls))
            tasks = []
            for url in config.urls:
                tasks.append(_fetch(client, url))

            for coro in asyncio.as_completed(tasks):
                result = await coro
                if result:
                    results.append(result)
                progress.advance(task)

    return results
