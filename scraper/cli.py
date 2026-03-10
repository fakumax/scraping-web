"""
ScrapKit CLI — Interfaz de línea de comandos.

Ejemplos:
  python -m scraper scrape https://example.com
  python -m scraper scrape https://example.com --browser --format csv
  python -m scraper scrape https://a.com https://b.com --selector "precios=.price" --selector "titulos=h2"
"""
from __future__ import annotations
import asyncio
import click
from rich.console import Console
from rich.table import Table
from rich.panel import Panel

from .models import ScrapeConfig, PageResult
from .engine import scrape_static
from .browser import scrape_dynamic
from .exporters import export

console = Console()


def show_summary(results: list[PageResult]) -> None:
    """Muestra un resumen en tabla Rich."""
    table = Table(title="Resultados del Scraping", show_lines=True)
    table.add_column("URL", style="cyan", max_width=60)
    table.add_column("Status", justify="center")
    table.add_column("Título", style="green", max_width=40)
    table.add_column("Links", justify="right")
    table.add_column("Imgs", justify="right")
    table.add_column("Textos", justify="right")

    for r in results:
        status_style = "green" if r.status_code == 200 else "red"
        table.add_row(
            r.url[:60],
            f"[{status_style}]{r.status_code}[/{status_style}]",
            r.title[:40] if r.title else "—",
            str(len(r.links)),
            str(len(r.images)),
            str(len(r.texts)),
        )
    console.print(table)


@click.group()
@click.version_option("1.0.0", prog_name="ScrapKit")
def cli():
    """ScrapKit 2026 — Scraping moderno, async y potente."""
    pass


@cli.command()
@click.argument("urls", nargs=-1, required=True)
@click.option("--browser", "-b", is_flag=True, help="Usar Playwright para páginas con JS.")
@click.option("--format", "-f", "fmt", default="json", type=click.Choice(["json", "csv"]), help="Formato de salida.")
@click.option("--output", "-o", default="output", help="Nombre del archivo de salida (sin extensión).")
@click.option("--selector", "-s", multiple=True, help='Selector CSS personalizado: "nombre=selector"')
@click.option("--concurrent", "-c", default=5, help="Máx. requests simultáneos.")
@click.option("--timeout", "-t", default=30, help="Timeout por request (seg).")
@click.option("--delay", "-d", default=1.0, help="Delay entre requests (seg).")
@click.option("--follow", is_flag=True, help="Seguir links encontrados (1 nivel).")
def scrape(urls, browser, fmt, output, selector, concurrent, timeout, delay, follow):
    """Scrapea una o varias URLs."""

    # Parsear selectores personalizados
    selectors: dict[str, str] = {}
    for s in selector:
        if "=" in s:
            name, sel = s.split("=", 1)
            selectors[name.strip()] = sel.strip()

    console.print(Panel.fit(
        f"[bold]ScrapKit 2026[/bold]\n"
        f"URLs: {len(urls)} | Modo: {'browser' if browser else 'httpx'} | "
        f"Formato: {fmt} | Concurrencia: {concurrent}",
        border_style="blue",
    ))

    config = ScrapeConfig(
        urls=list(urls),
        selectors=selectors,
        use_browser=browser,
        max_concurrent=concurrent,
        timeout=timeout,
        output_format=fmt,
        output_file=output,
        follow_links=follow,
        delay=delay,
    )

    # Ejecutar scraping
    if config.use_browser:
        results = asyncio.run(scrape_dynamic(config))
    else:
        results = asyncio.run(scrape_static(config))

    # Seguir links (1 nivel)
    if config.follow_links and results:
        all_links: list[str] = []
        seen = set(config.urls)
        for r in results:
            for link in r.links:
                if link not in seen:
                    seen.add(link)
                    all_links.append(link)
        if all_links:
            console.print(f"\n[yellow]Siguiendo {len(all_links)} links encontrados...[/]")
            follow_config = config.model_copy(update={
                "urls": all_links[:50],  # Limitar a 50 para seguridad
                "follow_links": False,
            })
            if config.use_browser:
                extra = asyncio.run(scrape_dynamic(follow_config))
            else:
                extra = asyncio.run(scrape_static(follow_config))
            results.extend(extra)

    if not results:
        console.print("[red]No se obtuvieron resultados.[/]")
        return

    # Mostrar resumen y exportar
    show_summary(results)
    export(results, config.output_file, config.output_format)


@cli.command()
def info():
    """Muestra información del sistema."""
    import platform
    import sys
    console.print(Panel.fit(
        f"[bold]ScrapKit 2026[/bold]\n"
        f"Python: {sys.version}\n"
        f"OS: {platform.system()} {platform.release()}\n"
        f"Arch: {platform.machine()}",
        border_style="green",
    ))
