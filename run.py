"""
ScrapKit — Script rápido.

1. Pega la URL en el archivo 'url.txt' (una URL por línea).
2. Ejecuta:  python run.py
3. Los resultados se guardan en tu carpeta Descargas dentro de una subcarpeta
   con el nombre del sitio web.
"""
from __future__ import annotations
import asyncio
import sys
from pathlib import Path
from urllib.parse import urlparse

from rich.console import Console
from rich.panel import Panel

# Añadir la carpeta del proyecto al path para importar el módulo scraper
sys.path.insert(0, str(Path(__file__).resolve().parent))

from scraper.downloader import download_site

console = Console()

URL_FILE = Path(__file__).resolve().parent / "url.txt"


def get_downloads_folder() -> Path:
    """Obtiene la carpeta Descargas del SO (Windows, Mac, Linux)."""
    downloads = Path.home() / "Downloads"
    if not downloads.exists():
        # Intentar variante en español
        downloads = Path.home() / "Descargas"
    if not downloads.exists():
        # Fallback: crear en home
        downloads = Path.home() / "Downloads"
        downloads.mkdir(exist_ok=True)
    return downloads


def domain_name(url: str) -> str:
    """Extrae un nombre limpio del dominio para usar como carpeta."""
    parsed = urlparse(url)
    host = parsed.hostname or "sitio"
    # Quitar www. y limpiar
    host = host.removeprefix("www.")
    # Reemplazar puntos por guiones bajos para nombre de carpeta válido
    return host.replace(".", "_")


def read_urls() -> list[str]:
    """Lee las URLs del archivo url.txt."""
    if not URL_FILE.exists():
        console.print(f"[red]No se encontró el archivo:[/] {URL_FILE}")
        console.print("[yellow]Crea un archivo 'url.txt' con una URL por línea.[/]")
        sys.exit(1)

    text = URL_FILE.read_text(encoding="utf-8").strip()
    if not text:
        console.print("[red]El archivo url.txt está vacío.[/]")
        console.print("[yellow]Pega al menos una URL en el archivo.[/]")
        sys.exit(1)

    urls = []
    for line in text.splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            urls.append(line)

    if not urls:
        console.print("[red]No se encontraron URLs válidas en url.txt.[/]")
        sys.exit(1)

    return urls


def main():
    urls = read_urls()

    for url in urls:
        folder_name = domain_name(url)
        downloads = get_downloads_folder()
        output_dir = downloads / folder_name

        console.print(Panel.fit(
            f"[bold cyan]ScrapKit 2026[/bold cyan]\n\n"
            f"  URL:     {url}\n"
            f"  Destino: {output_dir}",
            border_style="blue",
            title="🔍 Descarga completa",
        ))

        result = asyncio.run(download_site(url, output_dir))

        stats = result["stats"]
        console.print(f"\n[bold green]✓ Descarga completada:[/]")
        console.print(f"  HTML:     {stats['html']}")
        console.print(f"  CSS:      {stats['css']}")
        console.print(f"  JS:       {stats['js']}")
        console.print(f"  Imágenes: {stats['images']}")
        console.print(f"  Fuentes:  {stats['fonts']}")
        console.print(f"  Otros:    {stats['other']}")
        console.print(f"  Total:    {result['total_downloaded']} archivos")

        if result["failed"]:
            console.print(f"  [yellow]Fallidos: {len(result['failed'])}[/]")

        console.print(f"\n[bold green]📁 Guardado en:[/] {output_dir}")
        console.print(f"   Abre [bold]index.html[/] en tu navegador para verlo.")


if __name__ == "__main__":
    main()
