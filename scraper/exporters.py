"""Exportadores de resultados a JSON y CSV."""
from __future__ import annotations
import csv
import json
from pathlib import Path
from rich.console import Console

from .models import PageResult

console = Console()


def export_json(results: list[PageResult], filepath: str) -> Path:
    """Exporta resultados a JSON."""
    path = Path(filepath).with_suffix(".json")
    data = [r.model_dump() for r in results]
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    console.print(f"[green]✓[/] Guardado → {path}  ({len(results)} páginas)")
    return path


def export_csv(results: list[PageResult], filepath: str) -> Path:
    """Exporta resultados a CSV (una fila por página)."""
    path = Path(filepath).with_suffix(".csv")
    if not results:
        path.write_text("", encoding="utf-8")
        return path

    fieldnames = [
        "url", "status_code", "title", "meta_description",
        "headings", "links", "images", "texts", "custom_data",
    ]

    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for r in results:
            row = r.model_dump()
            # Convertir listas a strings separados por |
            for key in ("headings", "links", "images", "texts"):
                row[key] = " | ".join(row[key])
            row["custom_data"] = json.dumps(row["custom_data"], ensure_ascii=False)
            writer.writerow(row)

    console.print(f"[green]✓[/] Guardado → {path}  ({len(results)} páginas)")
    return path


def export(results: list[PageResult], filepath: str, fmt: str = "json") -> Path:
    """Exporta resultados en el formato indicado."""
    if fmt == "csv":
        return export_csv(results, filepath)
    return export_json(results, filepath)
