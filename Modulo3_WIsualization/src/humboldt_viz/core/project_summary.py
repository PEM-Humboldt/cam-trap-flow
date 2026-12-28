# Copyright (c) 2025-2026 Instituto de Investigación de Recursos Biológicos Alexander von Humboldt (Red OTUS).
# SPDX-License-Identifier: GPL-3.0-or-later

"""Indicadores operacionales y ranking taxonómico para un proyecto."""

from __future__ import annotations

import numpy as np
import pandas as pd

from .ecological_metrics import select_independent_records


def _mode(series: pd.Series) -> str:
    """Devuelve el valor no vacío más frecuente con desempate alfabético."""
    values = series.dropna().astype(str).str.strip()
    values = values[values.ne("")]
    if values.empty:
        return ""
    counts = values.value_counts()
    return str(sorted(counts[counts.eq(counts.max())].index)[0])


def hill_number(values: pd.Series, order: int) -> float:
    """Calcula diversidad efectiva de Hill para órdenes 0, 1 y 2."""
    counts = values.dropna().astype(str)
    counts = counts[counts.str.strip().ne("")].value_counts().to_numpy(dtype=float)
    if counts.size == 0:
        return 0.0
    if order == 0:
        return float(counts.size)
    proportions = counts / counts.sum()
    if order == 1:
        return float(np.exp(-(proportions * np.log(proportions)).sum()))
    if order == 2:
        return float(1.0 / np.square(proportions).sum())
    raise ValueError("Solo se admiten los órdenes de Hill 0, 1 y 2.")


def _sampling_effort(deployments: pd.DataFrame) -> tuple[int, int]:
    """Calcula estaciones únicas y trampas/noche como la diferencia entre las fechas de operación."""
    if deployments.empty:
        return 0, 0
    frame = deployments.copy()
    frame["start_date"] = pd.to_datetime(frame["start_date"], errors="coerce")
    frame["end_date"] = pd.to_datetime(frame["end_date"], errors="coerce")
    key_columns = [
        column
        for column in ("project_id", "subproject_name", "deployment_id")
        if column in frame.columns
    ]
    frame = frame.dropna(subset=["deployment_id", "start_date", "end_date"])
    frame = frame.loc[frame["end_date"].ge(frame["start_date"])].copy()
    if key_columns:
        frame = frame.drop_duplicates(key_columns, keep="first")
    days = (
        frame["end_date"].dt.normalize() - frame["start_date"].dt.normalize()
    ).dt.days.clip(lower=0)
    if "placename" in frame.columns:
        station_names = frame["placename"].astype("string").str.strip().dropna()
        station_names = station_names.loc[station_names.ne("")]
        sampling_stations = int(station_names.nunique())
    else:
        sampling_stations = 0
    return sampling_stations, int(days.sum())


def build_project_indicators(
    images: pd.DataFrame,
    deployments: pd.DataFrame,
    *,
    interval_minutes: int = 30,
    class_column: str | None = "class",
) -> dict[str, float | int]:
    """Resume imágenes, esfuerzo y diversidad del proyecto activo."""
    independent = select_independent_records(
        images,
        deployments,
        minutes=interval_minutes,
    )
    sampling_stations, camera_nights = _sampling_effort(deployments)
    class_values = (
        independent[class_column].astype("string").str.strip()
        if class_column and class_column in independent.columns
        else pd.Series("", index=independent.index, dtype="string")
    )
    mammals = independent.loc[
        class_values.str.casefold().eq("mammalia"), "scientific_name"
    ].nunique()
    birds = independent.loc[
        class_values.str.casefold().eq("aves"), "scientific_name"
    ].nunique()
    species = independent["scientific_name"]
    return {
        "images": int(len(images)),
        "independent_records": int(len(independent)),
        "sampling_stations": sampling_stations,
        "camera_nights": camera_nights,
        "species": int(species.nunique()),
        "mammals": int(mammals),
        "birds": int(birds),
        "hill_0": round(hill_number(species, 0), 2),
        "hill_1": round(hill_number(species, 1), 2),
        "hill_2": round(hill_number(species, 2), 2),
    }


def build_species_ranking(
    images: pd.DataFrame,
    deployments: pd.DataFrame,
    *,
    interval_minutes: int = 30,
) -> pd.DataFrame:
    """Genera el ranking de especies con imágenes y registros independientes."""
    independent = select_independent_records(
        images,
        deployments,
        minutes=interval_minutes,
    )
    image_counts = images.groupby("scientific_name", observed=True).size().rename(
        "Número de imágenes"
    )
    independent_counts = (
        independent.groupby("scientific_name", observed=True)
        .size()
        .rename("Registros independientes")
    )
    base = pd.concat([image_counts, independent_counts], axis=1).fillna(0).reset_index()
    base[["Número de imágenes", "Registros independientes"]] = base[
        ["Número de imágenes", "Registros independientes"]
    ].astype(int)

    taxonomy_columns = [
        column for column in ("class", "order", "family", "genus") if column in images
    ]
    if taxonomy_columns:
        taxonomy = (
            images[["scientific_name", *taxonomy_columns]]
            .groupby("scientific_name", as_index=False, observed=True)
            .agg({column: _mode for column in taxonomy_columns})
        )
        base = base.merge(taxonomy, on="scientific_name", how="left")

    base = base.sort_values(
        ["Registros independientes", "scientific_name"],
        ascending=[False, True],
    ).reset_index(drop=True)
    base.insert(0, "Ranking", np.arange(1, len(base) + 1))
    rename = {
        "scientific_name": "Especie",
        "class": "Clase",
        "order": "Orden",
        "family": "Familia",
        "genus": "Género",
    }
    base = base.rename(columns=rename)
    columns = [
        "Ranking",
        "Especie",
        "Clase",
        "Orden",
        "Familia",
        "Género",
        "Número de imágenes",
        "Registros independientes",
    ]
    for column in columns:
        if column not in base:
            base[column] = "" if column not in {"Ranking", "Número de imágenes", "Registros independientes"} else 0
    return base[columns]
