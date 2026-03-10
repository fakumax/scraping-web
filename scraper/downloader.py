"""Descargador completo de sitios — HTML + CSS + JS + imágenes + fuentes."""
from __future__ import annotations
import asyncio
import mimetypes
import re
import ssl
from pathlib import Path
from urllib.parse import urljoin, urlparse, unquote

import truststore
import httpx
from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn, TaskProgressColumn, DownloadColumn

console = Console()

DEFAULT_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept": "*/*",
    "Accept-Language": "es,en;q=0.9",
}

# Extensiones que queremos descargar
ASSET_EXTENSIONS = {
    ".css", ".js", ".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".avif",
    ".ico", ".woff", ".woff2", ".ttf", ".eot", ".otf", ".mp4", ".webm",
    ".json", ".xml", ".map",
}


def _url_to_local_path(url: str, base_url: str, output_dir: Path) -> Path:
    """Convierte una URL a una ruta local relativa dentro de output_dir."""
    parsed = urlparse(url)
    base_parsed = urlparse(base_url)

    # Solo descargar del mismo dominio
    if parsed.hostname and parsed.hostname != base_parsed.hostname:
        # Para assets externos, guardar en _external/dominio/
        local = Path("_external") / parsed.hostname / parsed.path.lstrip("/")
    else:
        local = Path(parsed.path.lstrip("/"))

    # Google Fonts CSS: la URL no tiene extensión pero es CSS
    if parsed.hostname and "fonts.googleapis.com" in parsed.hostname:
        # Crear nombre basado en query params, limpiando caracteres ilegales en Windows
        query = parsed.query.replace("&", "_").replace("=", "-").replace("|", "_").replace("+", "_")
        query = re.sub(r'[:<>?*"\\|,;]', '_', query)
        local = Path("_external") / "fonts" / f"google-fonts-{query[:80]}.css"
    elif parsed.hostname and "fonts.gstatic.com" in parsed.hostname:
        # Fuentes woff2 de Google — guardar en _external/fonts/
        fname = Path(parsed.path).name
        local = Path("_external") / "fonts" / fname
    else:
        # Si no tiene extensión o termina en /, asumir index.html
        if not local.suffix or local.name.endswith("/"):
            local = local / "index.html"

    # Limpiar query strings del nombre
    name = local.name.split("?")[0].split("#")[0]
    if not name:
        name = "index.html"
    local = local.parent / name

    return output_dir / local


def _extract_asset_urls(html: str, base_url: str) -> list[str]:
    """Extrae URLs de assets del HTML: CSS, JS, imágenes, fuentes, etc."""
    urls: set[str] = set()

    # Patrones para encontrar URLs en atributos HTML
    patterns = [
        r'(?:href|src|data-src|data-bg|poster)\s*=\s*"([^"]+)"',
        r"(?:href|src|data-src|data-bg|poster)\s*=\s*'([^']+)'",
        r'(?:srcset)\s*=\s*"([^"]+)"',
    ]

    for pattern in patterns:
        for match in re.finditer(pattern, html, re.IGNORECASE):
            raw = match.group(1)
            # srcset tiene varias URLs separadas por coma
            if "srcset" in pattern.lower():
                for part in raw.split(","):
                    part = part.strip().split()[0] if part.strip() else ""
                    if part:
                        urls.add(part)
            else:
                urls.add(raw)

    # URLs en CSS inline (background-image, etc.)
    css_url_pattern = r'url\(\s*["\']?([^"\')\s]+)["\']?\s*\)'
    for match in re.finditer(css_url_pattern, html, re.IGNORECASE):
        urls.add(match.group(1))

    # Filtrar y resolver URLs
    resolved: list[str] = []
    for u in urls:
        u = u.strip()
        if not u or u.startswith(("data:", "javascript:", "mailto:", "#", "blob:")):
            continue
        full = urljoin(base_url, u)
        resolved.append(full)

    return resolved


def _extract_css_urls(css_text: str, css_url: str) -> list[str]:
    """Extrae URLs referenciadas dentro de archivos CSS (fuentes, imágenes)."""
    urls: list[str] = []
    # URLs en url()
    pattern = r'url\(\s*["\']?([^"\')\s]+)["\']?\s*\)'
    for match in re.finditer(pattern, css_text):
        raw = match.group(1)
        if raw.startswith("data:"):
            continue
        full = urljoin(css_url, raw)
        urls.append(full)
    # @import url(...)
    import_pattern = r'@import\s+url\(["\']?([^"\')]+)["\']?\)'
    for match in re.finditer(import_pattern, css_text):
        raw = match.group(1)
        full = urljoin(css_url, raw)
        urls.append(full)
    return urls


def _rewrite_html_paths(html: str, base_url: str, output_dir: Path) -> str:
    """Reescribe las URLs en el HTML para que apunten a los archivos locales."""

    def _replace_url(match: re.Match) -> str:
        original = match.group(0)
        url_value = match.group(1)

        if not url_value or url_value.startswith(("data:", "javascript:", "mailto:", "#", "blob:")):
            return original

        full_url = urljoin(base_url, url_value)
        local_path = _url_to_local_path(full_url, base_url, output_dir)

        try:
            rel = local_path.relative_to(output_dir)
            new_path = str(rel).replace("\\", "/")
        except ValueError:
            return original

        return original.replace(url_value, new_path)

    # Reemplazar URLs en atributos
    result = re.sub(
        r'((?:href|src|data-src|data-bg|poster)\s*=\s*")([^"]*)"',
        lambda m: m.group(1) + _make_relative(m.group(2), base_url, output_dir) + '"',
        html, flags=re.IGNORECASE,
    )
    result = re.sub(
        r"((?:href|src|data-src|data-bg|poster)\s*=\s*')([^']*)'",
        lambda m: m.group(1) + _make_relative(m.group(2), base_url, output_dir) + "'",
        result, flags=re.IGNORECASE,
    )

    # Reemplazar URLs en url() de CSS inline
    result = re.sub(
        r'(url\(\s*["\']?)([^"\')\s]+)(["\']?\s*\))',
        lambda m: m.group(1) + _make_relative(m.group(2), base_url, output_dir) + m.group(3),
        result, flags=re.IGNORECASE,
    )

    return result


def _rewrite_css_paths(css_text: str, css_url: str, base_url: str, output_dir: Path) -> str:
    """Reescribe las URLs dentro de archivos CSS para rutas locales."""
    def _replace(m: re.Match) -> str:
        raw = m.group(1)
        if raw.startswith("data:"):
            return m.group(0)
        full = urljoin(css_url, raw)
        local = _url_to_local_path(full, base_url, output_dir)
        css_local = _url_to_local_path(css_url, base_url, output_dir)
        try:
            rel = local.relative_to(output_dir)
            css_rel = css_local.parent.relative_to(output_dir)
            # Ruta relativa desde el CSS al asset
            from os.path import relpath
            relative = relpath(str(rel), str(css_rel)).replace("\\", "/")
            return f"url({relative})"
        except ValueError:
            return m.group(0)

    result = re.sub(
        r'url\(\s*["\']?([^"\')\s]+)["\']?\s*\)',
        _replace,
        css_text, flags=re.IGNORECASE,
    )

    # También reescribir @import url(...)
    def _replace_import(m: re.Match) -> str:
        raw = m.group(2)
        if raw.startswith("data:"):
            return m.group(0)
        full = urljoin(css_url, raw)
        local = _url_to_local_path(full, base_url, output_dir)
        css_local = _url_to_local_path(css_url, base_url, output_dir)
        try:
            from os.path import relpath
            rel = local.relative_to(output_dir)
            css_rel_dir = css_local.parent.relative_to(output_dir)
            relative = relpath(str(rel), str(css_rel_dir)).replace("\\", "/")
            return f'@import url({m.group(1)}{relative}{m.group(3)})'
        except ValueError:
            return m.group(0)

    result = re.sub(
        r'@import\s+url\((["\']?)([^"\')\s]+)(["\']?)\)',
        _replace_import,
        result, flags=re.IGNORECASE,
    )

    return result


def _make_relative(url_value: str, base_url: str, output_dir: Path) -> str:
    """Convierte una URL a ruta relativa local."""
    if not url_value or url_value.startswith(("data:", "javascript:", "mailto:", "#", "blob:")):
        return url_value
    full_url = urljoin(base_url, url_value)
    local_path = _url_to_local_path(full_url, base_url, output_dir)
    try:
        rel = local_path.relative_to(output_dir)
        return str(rel).replace("\\", "/")
    except ValueError:
        return url_value


async def download_site(url: str, output_dir: Path, max_concurrent: int = 10, timeout: int = 30) -> dict:
    """Descarga un sitio completo: HTML + todos los assets."""
    output_dir.mkdir(parents=True, exist_ok=True)
    ssl_ctx = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    semaphore = asyncio.Semaphore(max_concurrent)
    downloaded: set[str] = set()
    failed: list[str] = []
    stats = {"html": 0, "css": 0, "js": 0, "images": 0, "fonts": 0, "other": 0}

    async def _download_file(client: httpx.AsyncClient, file_url: str, progress, task) -> bytes | None:
        if file_url in downloaded:
            return None
        downloaded.add(file_url)

        async with semaphore:
            try:
                resp = await client.get(file_url, timeout=timeout, follow_redirects=True)
                resp.raise_for_status()

                local_path = _url_to_local_path(file_url, url, output_dir)
                local_path.parent.mkdir(parents=True, exist_ok=True)
                local_path.write_bytes(resp.content)

                # Actualizar stats
                ext = local_path.suffix.lower()
                if ext in (".css",):
                    stats["css"] += 1
                elif ext in (".js",):
                    stats["js"] += 1
                elif ext in (".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".avif", ".ico"):
                    stats["images"] += 1
                elif ext in (".woff", ".woff2", ".ttf", ".eot", ".otf"):
                    stats["fonts"] += 1
                else:
                    stats["other"] += 1

                progress.advance(task)
                return resp.content
            except Exception as exc:
                failed.append(file_url)
                return None

    async with httpx.AsyncClient(http2=True, headers=DEFAULT_HEADERS, verify=ssl_ctx) as client:
        # 1) Descargar la página HTML principal
        console.print(f"[cyan]Descargando página principal...[/]")
        resp = await client.get(url, timeout=timeout, follow_redirects=True)
        resp.raise_for_status()
        html = resp.text
        final_url = str(resp.url)
        stats["html"] += 1

        # 2) Extraer todas las URLs de assets
        asset_urls = _extract_asset_urls(html, final_url)
        console.print(f"[cyan]Encontrados {len(asset_urls)} assets para descargar[/]")

        # 3) Descargar todos los assets
        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            BarColumn(),
            TaskProgressColumn(),
            console=console,
        ) as progress:
            task = progress.add_task("Descargando assets...", total=len(asset_urls))

            tasks = [_download_file(client, u, progress, task) for u in asset_urls]
            results = await asyncio.gather(*tasks)

        # 4) Escanear todos los CSS descargados y extraer sub-assets
        def _is_css_url(u: str) -> bool:
            p = urlparse(u)
            return (p.path.lower().endswith(".css")
                    or "fonts.googleapis.com" in (p.hostname or ""))

        css_urls = [u for u in asset_urls if _is_css_url(u)]
        extra_urls: list[str] = []
        for css_url_item in css_urls:
            css_path = _url_to_local_path(css_url_item, url, output_dir)
            if css_path.exists():
                css_text = css_path.read_text(encoding="utf-8", errors="replace")
                extra = _extract_css_urls(css_text, css_url_item)
                extra_urls.extend([u for u in extra if u not in downloaded])

        if extra_urls:
            console.print(f"[cyan]Encontrados {len(extra_urls)} assets adicionales en CSS[/]")
            with Progress(
                SpinnerColumn(),
                TextColumn("[progress.description]{task.description}"),
                BarColumn(),
                TaskProgressColumn(),
                console=console,
            ) as progress:
                task = progress.add_task("Descargando assets CSS...", total=len(extra_urls))
                tasks = [_download_file(client, u, progress, task) for u in extra_urls]
                await asyncio.gather(*tasks)

        # 4b) Los @import pueden traer CSS de Google Fonts con @font-face
        #     que a su vez referencian .woff2 en fonts.gstatic.com
        #     Buscamos esos CSS recién descargados y extraemos las fuentes.
        google_css_files = list(output_dir.glob("_external/fonts/google-fonts-*.css"))
        gfont_extra: list[str] = []
        for gcss_path in google_css_files:
            gcss_text = gcss_path.read_text(encoding="utf-8", errors="replace")
            for match in re.finditer(r'url\(\s*([^)]+)\s*\)', gcss_text):
                font_url = match.group(1).strip().strip("'\"")
                if font_url.startswith("http") and font_url not in downloaded:
                    gfont_extra.append(font_url)

        if gfont_extra:
            console.print(f"[cyan]Descargando {len(gfont_extra)} fuentes de Google Fonts...[/]")
            with Progress(
                SpinnerColumn(),
                TextColumn("[progress.description]{task.description}"),
                BarColumn(),
                TaskProgressColumn(),
                console=console,
            ) as progress:
                task = progress.add_task("Descargando Google Fonts...", total=len(gfont_extra))
                tasks = [_download_file(client, u, progress, task) for u in gfont_extra]
                await asyncio.gather(*tasks)

            # Reescribir los CSS de Google Fonts para apuntar a archivos locales
            for gcss_path in google_css_files:
                gcss_text = gcss_path.read_text(encoding="utf-8", errors="replace")
                def _replace_gfont_url(m: re.Match, _gcss_path=gcss_path) -> str:
                    raw = m.group(1).strip().strip("'\"")
                    if not raw.startswith("http"):
                        return m.group(0)
                    local = _url_to_local_path(raw, url, output_dir)
                    try:
                        from os.path import relpath
                        rel = relpath(str(local), str(_gcss_path.parent)).replace("\\", "/")
                        return f"url({rel})"
                    except ValueError:
                        return m.group(0)
                gcss_text = re.sub(r'url\(\s*([^)]+)\s*\)', _replace_gfont_url, gcss_text)
                gcss_path.write_text(gcss_text, encoding="utf-8")

        # 5) Reescribir CSS del sitio para rutas locales
        site_css_urls = [u for u in asset_urls if urlparse(u).path.lower().endswith(".css")]
        for css_url_item in site_css_urls:
            css_path = _url_to_local_path(css_url_item, url, output_dir)
            if css_path.exists():
                css_text = css_path.read_text(encoding="utf-8", errors="replace")
                rewritten = _rewrite_css_paths(css_text, css_url_item, url, output_dir)
                css_path.write_text(rewritten, encoding="utf-8")

        # 6) Reescribir HTML con rutas locales y guardar
        rewritten_html = _rewrite_html_paths(html, final_url, output_dir)
        html_path = _url_to_local_path(final_url, final_url, output_dir)
        html_path.parent.mkdir(parents=True, exist_ok=True)
        html_path.write_text(rewritten_html, encoding="utf-8")

        # También guardar como index.html en la raíz
        index_path = output_dir / "index.html"
        if not index_path.exists() or index_path != html_path:
            index_path.write_text(rewritten_html, encoding="utf-8")

    return {
        "stats": stats,
        "total_downloaded": len(downloaded),
        "failed": failed,
        "output_dir": str(output_dir),
    }
