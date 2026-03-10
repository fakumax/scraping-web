"""Parser HTML ultra-rápido con selectolax."""
from __future__ import annotations
from urllib.parse import urljoin
from selectolax.parser import HTMLParser
from .models import PageResult


def parse_html(html: str, url: str, custom_selectors: dict[str, str] | None = None) -> PageResult:
    """Parsea HTML y extrae datos estructurados."""
    tree = HTMLParser(html)

    # Título
    title_node = tree.css_first("title")
    title = title_node.text(strip=True) if title_node else ""

    # Meta description
    meta_node = tree.css_first('meta[name="description"]')
    meta_desc = meta_node.attributes.get("content", "") if meta_node else ""

    # Headings h1-h6
    headings: list[str] = []
    for level in range(1, 7):
        for node in tree.css(f"h{level}"):
            txt = node.text(strip=True)
            if txt:
                headings.append(f"h{level}: {txt}")

    # Links
    links: list[str] = []
    for a in tree.css("a[href]"):
        href = a.attributes.get("href", "")
        if href and not href.startswith(("javascript:", "#", "mailto:")):
            links.append(urljoin(url, href))

    # Imágenes
    images: list[str] = []
    for img in tree.css("img[src]"):
        src = img.attributes.get("src", "")
        if src:
            images.append(urljoin(url, src))

    # Textos de párrafos
    texts: list[str] = []
    for p in tree.css("p"):
        txt = p.text(strip=True)
        if txt:
            texts.append(txt)

    # Selectores personalizados
    custom_data: dict[str, list[str]] = {}
    if custom_selectors:
        for name, selector in custom_selectors.items():
            results = []
            for node in tree.css(selector):
                txt = node.text(strip=True)
                if txt:
                    results.append(txt)
            custom_data[name] = results

    return PageResult(
        url=url,
        status_code=200,
        title=title,
        meta_description=meta_desc,
        headings=headings,
        links=links,
        images=images,
        texts=texts,
        custom_data=custom_data,
    )
