"""Modelos de datos con Pydantic."""
from __future__ import annotations
from pydantic import BaseModel, HttpUrl
from typing import Any


class PageResult(BaseModel):
    """Resultado de scrapear una página."""
    url: str
    status_code: int
    title: str = ""
    meta_description: str = ""
    headings: list[str] = []
    links: list[str] = []
    images: list[str] = []
    texts: list[str] = []
    custom_data: dict[str, Any] = {}


class ScrapeConfig(BaseModel):
    """Configuración de un trabajo de scraping."""
    urls: list[str]
    selectors: dict[str, str] = {}
    use_browser: bool = False
    max_concurrent: int = 5
    timeout: int = 30
    headers: dict[str, str] = {}
    output_format: str = "json"  # json | csv
    output_file: str = "output"
    follow_links: bool = False
    max_depth: int = 1
    delay: float = 1.0  # segundos entre requests (respeto al servidor)
