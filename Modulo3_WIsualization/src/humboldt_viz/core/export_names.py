"""Nombres sugeridos para las descargas de WIsualization."""

import re


def export_stem(content: str, project_label: str, *details: str) -> str:
    """Combina el contenido, la etiqueta del proyecto y los filtros de la salida."""
    context = [re.sub(r"[\W_]+", "_", value).strip("_") for value in (content, project_label)]
    return "_".join(part for part in ("WIsualization", *context, *details) if part)
