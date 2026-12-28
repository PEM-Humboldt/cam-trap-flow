# Copyright (c) 2025-2026 Instituto de Investigación de Recursos Biológicos Alexander von Humboldt (Red OTUS).
# SPDX-License-Identifier: GPL-3.0-or-later

"""Validación estructural y de coberturas del paquete Camtrap DP."""

import json
from datetime import date
from pathlib import Path
from typing import Tuple, Any


def _validate_descriptor(descriptor: dict, basepath: Path):
    """Resuelve los recursos relativos desde el directorio del descriptor."""
    from frictionless import Package

    # Entregar el descriptor directamente evita interpretar «#» en la ruta
    # como un fragmento de URL.
    return Package.from_descriptor(descriptor, basepath=str(basepath)).validate()


def validate_datapackage(datapackage_path: str) -> Tuple[bool, Any]:
    """Valida el descriptor y sus recursos mediante Frictionless."""
    try:
        path = Path(datapackage_path).resolve()
        descriptor = json.loads(path.read_text(encoding="utf-8-sig"))
        report = _validate_descriptor(descriptor, path.parent)
        return bool(report.valid), report
    except Exception as exc:
        return False, str(exc)


def validate_coverage_metadata(datapackage: dict) -> tuple[bool, list[str]]:
    """Valida las coberturas espacial, temporal y taxonómica del descriptor."""
    errors: list[str] = []

    spatial = datapackage.get("spatial")
    if not isinstance(spatial, dict):
        errors.append("Falta la cobertura espacial.")
    else:
        if spatial.get("type") not in {"Point", "Polygon"}:
            errors.append("La cobertura espacial debe ser GeoJSON Point o Polygon.")
        bbox = spatial.get("bbox")
        if not isinstance(bbox, list) or len(bbox) != 4:
            errors.append("La cobertura espacial debe incluir un bbox de cuatro valores.")
        else:
            try:
                min_lon, min_lat, max_lon, max_lat = map(float, bbox)
                if min_lon > max_lon or min_lat > max_lat:
                    errors.append("Los límites de la cobertura espacial son inconsistentes.")
                if not (-180 <= min_lon <= 180 and -180 <= max_lon <= 180):
                    errors.append("La longitud de la cobertura espacial está fuera de rango.")
                if not (-90 <= min_lat <= 90 and -90 <= max_lat <= 90):
                    errors.append("La latitud de la cobertura espacial está fuera de rango.")
            except (TypeError, ValueError):
                errors.append("El bbox de la cobertura espacial debe ser numérico.")
        if "coordinates" not in spatial:
            errors.append("La cobertura espacial no contiene coordenadas.")

    temporal = datapackage.get("temporal")
    if not isinstance(temporal, dict):
        errors.append("Falta la cobertura temporal.")
    else:
        try:
            start = date.fromisoformat(str(temporal.get("start", "")))
            end = date.fromisoformat(str(temporal.get("end", "")))
            if start > end:
                errors.append("El inicio de la cobertura temporal es posterior al final.")
        except ValueError:
            errors.append("La cobertura temporal debe usar fechas ISO YYYY-MM-DD.")

    taxonomic = datapackage.get("taxonomic")
    if not isinstance(taxonomic, list):
        errors.append("Falta la cobertura taxonómica.")
    else:
        scientific_names: list[str] = []
        for index, item in enumerate(taxonomic):
            if not isinstance(item, dict) or not str(item.get("scientificName", "")).strip():
                errors.append(
                    f"La entrada taxonómica {index + 1} no contiene scientificName."
                )
                continue
            scientific_names.append(str(item["scientificName"]).strip())
        if len(scientific_names) != len(set(scientific_names)):
            errors.append("La cobertura taxonómica contiene nombres duplicados.")

    return not errors, errors
