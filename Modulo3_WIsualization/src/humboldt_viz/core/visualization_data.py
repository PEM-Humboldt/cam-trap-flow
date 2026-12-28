# Copyright (c) 2025-2026 Instituto de Investigación de Recursos Biológicos Alexander von Humboldt (Red OTUS).
# SPDX-License-Identifier: GPL-3.0-or-later

"""Filtros comunes y tablas reproducibles para las visualizaciones."""

from __future__ import annotations

from collections.abc import Iterable

import numpy as np
import pandas as pd


MAX_TIMELINE_STATIONS = 15


def _normalize_bound(value: pd.Timestamp | None) -> pd.Timestamp | None:
    if value is None or pd.isna(value):
        return None
    return pd.Timestamp(value).normalize()


def filter_images(
    images: pd.DataFrame,
    *,
    class_column: str | None = None,
    class_value: str | None = None,
    species: Iterable[str] | None = None,
    year: int | None = None,
    date_start: pd.Timestamp | None = None,
    date_end: pd.Timestamp | None = None,
) -> pd.DataFrame:
    """Aplica una misma política temporal y taxonómica a los registros."""
    frame = images.copy()
    frame["timestamp"] = pd.to_datetime(frame["timestamp"], errors="coerce")
    mask = frame["timestamp"].notna()

    if year is not None:
        mask &= frame["timestamp"].dt.year.eq(int(year))

    start = _normalize_bound(date_start)
    end = _normalize_bound(date_end)
    if start is not None:
        mask &= frame["timestamp"].ge(start)
    if end is not None:
        mask &= frame["timestamp"].lt(end + pd.Timedelta(days=1))

    if (
        class_column
        and class_column in frame.columns
        and class_value not in (None, "", "Todos")
    ):
        expected = (
            "Mammalia"
            if str(class_value).lower().startswith("mamal")
            else str(class_value)
        )
        actual = frame[class_column].astype("string").str.strip().str.casefold()
        mask &= actual.eq(expected.casefold()).fillna(False)

    selected_species = tuple(str(value) for value in (species or ()) if str(value).strip())
    if selected_species:
        mask &= frame["scientific_name"].isin(selected_species)

    return frame.loc[mask].copy()


def filter_deployments(
    deployments: pd.DataFrame,
    *,
    year: int | None = None,
    date_start: pd.Timestamp | None = None,
    date_end: pd.Timestamp | None = None,
    sampling_stations: Iterable[str] | None = None,
    clip_to_period: bool = True,
) -> pd.DataFrame:
    """Conserva cámaras activas en el periodo y, si corresponde, recorta sus fechas."""
    frame = deployments.copy()
    frame["start_date"] = pd.to_datetime(frame["start_date"], errors="coerce")
    frame["end_date"] = pd.to_datetime(frame["end_date"], errors="coerce")
    mask = frame[["start_date", "end_date"]].notna().all(axis=1)

    start = _normalize_bound(date_start)
    end = _normalize_bound(date_end)
    if year is not None:
        year_start = pd.Timestamp(year=int(year), month=1, day=1)
        year_end = pd.Timestamp(year=int(year), month=12, day=31)
        start = year_start if start is None else max(start, year_start)
        end = year_end if end is None else min(end, year_end)

    if start is not None:
        mask &= frame["end_date"].dt.normalize().ge(start)
    if end is not None:
        mask &= frame["start_date"].dt.normalize().le(end)
    frame = frame.loc[mask].copy()

    selected_stations = {
        str(value).strip() for value in (sampling_stations or ()) if str(value).strip()
    }
    if selected_stations and not frame.empty:
        station_frame = _station_deployments(frame)
        selected_indices = station_frame.index[
            station_frame["sampling_station"].isin(selected_stations)
        ]
        frame = frame.loc[frame.index.intersection(selected_indices)].copy()

    if clip_to_period and not frame.empty:
        if start is not None:
            frame["start_date"] = frame["start_date"].clip(lower=start)
        if end is not None:
            frame["end_date"] = frame["end_date"].clip(upper=end)
    return frame


def build_accumulation_table(images: pd.DataFrame) -> pd.DataFrame:
    """Construye la serie diaria observada usada por la curva de acumulación."""
    if images.empty:
        return pd.DataFrame(
            columns=[
                "date",
                "detections",
                "species_detected",
                "new_species",
                "cumulative_species",
            ]
        )
    frame = images.copy()
    frame["date"] = pd.to_datetime(frame["timestamp"], errors="coerce").dt.normalize()
    frame = frame.dropna(subset=["date", "scientific_name"])
    if frame.empty:
        return build_accumulation_table(frame)

    date_range = pd.date_range(frame["date"].min(), frame["date"].max(), freq="D")
    grouped = frame.groupby("date")["scientific_name"].agg(
        detections="size",
        species=lambda values: tuple(sorted(set(map(str, values)))),
    )
    seen: set[str] = set()
    rows = []
    for date in date_range:
        species_today = set(grouped.at[date, "species"]) if date in grouped.index else set()
        new_species = sorted(species_today.difference(seen))
        seen.update(species_today)
        rows.append(
            {
                "date": date,
                "detections": int(grouped.at[date, "detections"]) if date in grouped.index else 0,
                "species_detected": " | ".join(sorted(species_today)),
                "new_species": " | ".join(new_species),
                "cumulative_species": len(seen),
            }
        )
    return pd.DataFrame(rows)


def sampling_station_labels(frame: pd.DataFrame) -> pd.Series:
    """Usa el nombre de la estación y, si falta, el identificador del evento."""
    if "placename" in frame.columns:
        stations = frame["placename"].astype("string").str.strip()
    else:
        stations = pd.Series(pd.NA, index=frame.index, dtype="string")
    fallback = "Estación " + frame["deployment_id"].astype("string")
    return stations.mask(stations.isna() | stations.eq(""), fallback)


def _station_deployments(deployments: pd.DataFrame) -> pd.DataFrame:
    """Normaliza la relación entre cámaras y estaciones de muestreo."""
    frame = deployments.copy()
    frame["start_date"] = pd.to_datetime(frame["start_date"], errors="coerce").dt.normalize()
    frame["end_date"] = pd.to_datetime(frame["end_date"], errors="coerce").dt.normalize()
    frame = frame.dropna(subset=["deployment_id", "start_date", "end_date"]).copy()
    frame["deployment_id"] = frame["deployment_id"].astype(str)
    frame["sampling_station"] = sampling_station_labels(frame)
    return frame


def _attach_sampling_stations(
    images: pd.DataFrame,
    deployments: pd.DataFrame,
) -> pd.DataFrame:
    """Asocia cada imagen con la estación activa en la fecha de captura."""
    if images.empty or deployments.empty:
        return images.iloc[0:0].copy()
    frame = images.copy()
    frame["timestamp"] = pd.to_datetime(frame["timestamp"], errors="coerce")
    frame["date"] = frame["timestamp"].dt.normalize()
    frame["_image_order"] = np.arange(len(frame))
    stations = _station_deployments(deployments)
    merge_keys = ["deployment_id"]
    if "project_id" in frame.columns and "project_id" in stations.columns:
        merge_keys.insert(0, "project_id")
    linked = frame.merge(
        stations[[*merge_keys, "sampling_station", "start_date", "end_date"]],
        on=merge_keys,
        how="inner",
    )
    linked = linked.loc[
        linked["date"].between(linked["start_date"], linked["end_date"])
    ].drop_duplicates("_image_order")
    return linked


def build_deployment_ranges_table(deployments: pd.DataFrame) -> pd.DataFrame:
    """Devuelve los periodos operativos por estación y cámara."""
    station_frame = _station_deployments(deployments)
    columns = [
        column
        for column in (
            "project_id",
            "sampling_station",
            "placename",
            "deployment_id",
            "start_date",
            "end_date",
        )
        if column in station_frame
    ]
    result = station_frame.loc[:, columns].copy()
    if result.empty:
        result["duration_days"] = pd.Series(dtype="Int64")
        return result
    result["duration_days"] = (
        result["end_date"].dt.normalize() - result["start_date"].dt.normalize()
    ).dt.days.add(1).astype("Int64")
    return result.sort_values(
        ["sampling_station", "start_date", "deployment_id"]
    ).reset_index(drop=True)


def build_activity_table(images: pd.DataFrame) -> pd.DataFrame:
    """Expone las observaciones horarias entregadas al estimador de densidad."""
    preferred = [
        "project_id",
        "deployment_id",
        "image_id",
        "timestamp",
        "scientific_name",
        "_source_file",
        "_source_row",
    ]
    columns = [column for column in preferred if column in images.columns]
    result = images.loc[:, columns].copy()
    result["date"] = result["timestamp"].dt.normalize()
    result["hour"] = result["timestamp"].dt.hour
    result["decimal_hour"] = (
        result["timestamp"].dt.hour
        + result["timestamp"].dt.minute.div(60)
        + result["timestamp"].dt.second.div(3600)
    )
    return result.sort_values(["scientific_name", "timestamp"]).reset_index(drop=True)


def build_presence_absence_table(
    images: pd.DataFrame,
    deployments: pd.DataFrame,
    species: str,
) -> pd.DataFrame:
    """Construye la matriz estación-día representada en la gráfica."""
    if deployments.empty:
        return pd.DataFrame(
            columns=[
                "sampling_station",
                "date",
                "scientific_name",
                "operational",
                "presence",
            ]
        )
    station_frame = _station_deployments(deployments)
    start = station_frame["start_date"].min().normalize()
    end = station_frame["end_date"].max().normalize()
    dates = pd.date_range(start, end, freq="D")
    station_names = sorted(station_frame["sampling_station"].dropna().astype(str).unique())
    grid = pd.MultiIndex.from_product(
        [station_names, dates], names=["sampling_station", "date"]
    ).to_frame(index=False)
    operation_rows = []
    for row in station_frame.itertuples(index=False):
        for date in pd.date_range(row.start_date, row.end_date, freq="D"):
            operation_rows.append((str(row.sampling_station), date))
    operational = pd.DataFrame(
        operation_rows, columns=["sampling_station", "date"]
    ).drop_duplicates().assign(operational=1)

    detections = _attach_sampling_stations(
        images.loc[images["scientific_name"].eq(species)].copy(),
        station_frame,
    )
    detected = (
        detections[["sampling_station", "date"]]
        .dropna()
        .drop_duplicates()
        .assign(presence=1)
    )
    grid = grid.merge(operational, on=["sampling_station", "date"], how="left")
    grid = grid.merge(detected, on=["sampling_station", "date"], how="left")
    grid["operational"] = grid["operational"].fillna(0).astype("int8")
    grid["presence"] = grid["presence"].fillna(0).astype("int8")
    grid.insert(2, "scientific_name", species)
    return grid


def build_presence_export_table(
    images: pd.DataFrame,
    deployments: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """Resume presencia diaria de todas las especies del periodo filtrado.

    Solo conserva combinaciones con detección. Esto evita generar millones de
    filas de ceros y garantiza que la descarga incluya todas las especies,
    aunque la matriz visible se concentre en una sola.
    """
    columns = [
        "project_id",
        "sampling_station",
        "deployment_id",
        "date",
        "scientific_name",
        "class",
        "order",
        "family",
        "genus",
        "image_count",
        "presence",
    ]
    if images.empty:
        return pd.DataFrame(columns=columns)
    frame = (
        _attach_sampling_stations(images, deployments)
        if deployments is not None
        else images.copy()
    )
    frame["date"] = pd.to_datetime(frame["timestamp"], errors="coerce").dt.normalize()
    group_columns = [
        column
        for column in (
            "project_id",
            "sampling_station",
            "deployment_id",
            "date",
            "scientific_name",
            "class",
            "order",
            "family",
            "genus",
        )
        if column in frame.columns
    ]
    result = (
        frame.dropna(subset=["deployment_id", "date", "scientific_name"])
        .groupby(group_columns, dropna=False, observed=True)
        .size()
        .rename("image_count")
        .reset_index()
    )
    result["presence"] = 1
    sort_columns = [
        column
        for column in ("scientific_name", "sampling_station", "deployment_id", "date")
        if column in result.columns
    ]
    return result.sort_values(sort_columns).reset_index(drop=True)
