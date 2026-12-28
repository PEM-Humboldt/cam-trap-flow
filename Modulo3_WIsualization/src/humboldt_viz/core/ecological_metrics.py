# Copyright (c) 2025-2026 Instituto de Investigación de Recursos Biológicos Alexander von Humboldt (Red OTUS).
# SPDX-License-Identifier: GPL-3.0-or-later

"""Métricas ecológicas basadas en eventos independientes de fototrampeo."""

from __future__ import annotations

import re

import numpy as np
import pandas as pd

from .visualization_data import sampling_station_labels


INDEPENDENCE_MINUTES = 30
NO_EVENT = "Sin evento"


def _clean_text(series: pd.Series) -> pd.Series:
    result = series.astype("string").str.strip()
    return result.mask(result.eq(""))


def _normalized_deployments(deployments: pd.DataFrame) -> pd.DataFrame:
    """Normaliza la dimensión de deployments usada por las tres métricas."""
    required = {"project_id", "deployment_id", "start_date", "end_date"}
    missing = required.difference(deployments.columns)
    if missing:
        raise ValueError(
            "No es posible construir las métricas ecológicas. Faltan en deployments: "
            + ", ".join(sorted(missing))
            + "."
        )

    frame = deployments.copy()
    frame["project_id"] = _clean_text(frame["project_id"])
    frame["deployment_id"] = _clean_text(frame["deployment_id"])
    frame["start_date"] = pd.to_datetime(frame["start_date"], errors="coerce")
    frame["end_date"] = pd.to_datetime(frame["end_date"], errors="coerce")
    if "subproject_name" in frame.columns:
        frame["sampling_event"] = _clean_text(frame["subproject_name"]).fillna(NO_EVENT)
    else:
        frame["sampling_event"] = NO_EVENT

    valid = (
        frame[["project_id", "deployment_id", "start_date", "end_date"]]
        .notna()
        .all(axis=1)
        & frame["end_date"].ge(frame["start_date"])
    )
    frame = frame.loc[valid].copy()
    frame["sampling_station"] = sampling_station_labels(frame)
    frame["deployment_key"] = (
        frame["project_id"].astype(str)
        + "||"
        + frame["sampling_event"].astype(str)
        + "||"
        + frame["deployment_id"].astype(str)
    )
    return frame.drop_duplicates(
        ["deployment_key", "start_date", "end_date"], keep="first"
    )


_MONTHS = {
    "enero": 1,
    "febrero": 2,
    "marzo": 3,
    "abril": 4,
    "mayo": 5,
    "junio": 6,
    "julio": 7,
    "agosto": 8,
    "septiembre": 9,
    "setiembre": 9,
    "octubre": 10,
    "noviembre": 11,
    "diciembre": 12,
}


def event_sort_key(value: str) -> tuple[int, int, str]:
    """Ordena eventos de forma cronológica usando año, mes o semestre."""
    text = str(value).strip()
    lowered = text.casefold()
    year_match = re.search(r"(?:19|20)\d{2}", lowered)
    year = int(year_match.group(0)) if year_match else 9999
    month = 0
    for month_name, month_number in _MONTHS.items():
        if month_name in lowered:
            month = month_number
            break
    if month == 0:
        semester_match = re.search(r"(?:19|20)\d{2}[_\- ]?([12])(?:\D|$)", lowered)
        if semester_match:
            month = 6 if semester_match.group(1) == "1" else 12
    return year, month, lowered


def sampling_events(deployments: pd.DataFrame) -> list[str]:
    """Lista eventos con nombre en orden cronológico ascendente."""
    frame = _normalized_deployments(deployments)
    events = [
        event
        for event in frame["sampling_event"].dropna().astype(str).unique()
        if event.strip().casefold() != NO_EVENT.casefold()
    ]
    return sorted(events, key=event_sort_key)


def _attach_sampling_event(
    images: pd.DataFrame,
    deployments: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Asocia cada observación con un único evento y deployment válido.

    Cuando un identificador de deployment aparece en varios eventos, el periodo de
    instalación determina la correspondencia. La fila original nunca se multiplica.
    """
    required = {"project_id", "deployment_id", "timestamp", "scientific_name"}
    missing = required.difference(images.columns)
    if missing:
        raise ValueError(
            "No es posible construir registros independientes. Faltan en images: "
            + ", ".join(sorted(missing))
            + "."
        )

    observations = images.copy()
    observations["project_id"] = _clean_text(observations["project_id"])
    observations["deployment_id"] = _clean_text(observations["deployment_id"])
    observations["scientific_name"] = _clean_text(observations["scientific_name"])
    observations["timestamp"] = pd.to_datetime(observations["timestamp"], errors="coerce")
    observations = observations.dropna(
        subset=["project_id", "deployment_id", "scientific_name", "timestamp"]
    ).copy()
    observations["_observation_order"] = np.arange(len(observations))

    deployment_frame = _normalized_deployments(deployments)
    link_columns = [
        "project_id",
        "deployment_id",
        "sampling_event",
        "deployment_key",
        "sampling_station",
        "start_date",
        "end_date",
    ]
    candidates = observations.merge(
        deployment_frame[link_columns],
        on=["project_id", "deployment_id"],
        how="inner",
        validate="many_to_many",
    )
    candidates["_period_match"] = candidates["timestamp"].dt.normalize().between(
        candidates["start_date"].dt.normalize(),
        candidates["end_date"].dt.normalize(),
    )
    candidates = (
        candidates.loc[candidates["_period_match"]]
        .sort_values(["_observation_order", "start_date", "sampling_event"])
        .drop_duplicates("_observation_order", keep="first")
        .drop(columns=["_period_match"])
    )
    return candidates, deployment_frame


def select_independent_records(
    images: pd.DataFrame,
    deployments: pd.DataFrame,
    *,
    minutes: int = INDEPENDENCE_MINUTES,
) -> pd.DataFrame:
    """Conserva registros separados por el intervalo desde el último retenido."""
    if minutes < 0:
        raise ValueError("El intervalo de independencia no puede ser negativo.")

    observations, _ = _attach_sampling_event(images, deployments)
    group_columns = [
        "project_id",
        "sampling_event",
        "deployment_id",
        "scientific_name",
    ]
    ordered = observations.sort_values(group_columns + ["timestamp"]).copy()
    if minutes == 0 or ordered.empty:
        return ordered.reset_index(drop=True)

    threshold = pd.Timedelta(minutes=minutes)
    keep: list[int] = []
    for _, group in ordered.groupby(group_columns, sort=False, observed=True):
        last_kept = None
        for index, timestamp in group["timestamp"].items():
            if last_kept is None or timestamp - last_kept >= threshold:
                keep.append(index)
                last_kept = timestamp
    return ordered.loc[keep].sort_values(group_columns + ["timestamp"]).reset_index(drop=True)


def _selected_events(
    independent: pd.DataFrame,
    deployments: pd.DataFrame,
    event: str | None,
    *,
    max_events: int | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame, list[str]]:
    deployment_frame = _normalized_deployments(deployments)
    if event:
        events = [str(event)]
    else:
        available = set(independent["sampling_event"].dropna().astype(str))
        available.update(deployment_frame["sampling_event"].dropna().astype(str))
        available = {
            value
            for value in available
            if value.strip().casefold() != NO_EVENT.casefold()
        }
        events = sorted(available, key=event_sort_key)
        if max_events is not None:
            events = events[-max_events:]
    return (
        independent.loc[independent["sampling_event"].isin(events)].copy(),
        deployment_frame.loc[deployment_frame["sampling_event"].isin(events)].copy(),
        events,
    )


def _top_species(independent: pd.DataFrame, top_n: int) -> pd.DataFrame:
    ranking = (
        independent.groupby("scientific_name", observed=True)
        .size()
        .rename("independent_records")
        .reset_index()
        .sort_values(["independent_records", "scientific_name"], ascending=[False, True])
        .head(top_n)
        .reset_index(drop=True)
    )
    ranking["ranking"] = np.arange(1, len(ranking) + 1)
    return ranking


def build_occupancy_table(
    independent: pd.DataFrame,
    deployments: pd.DataFrame,
    *,
    event: str | None = None,
    top_n: int = 15,
    max_events: int | None = None,
) -> pd.DataFrame:
    """Calcula estaciones con detección sobre estaciones activas por temporada y especie."""
    selected, deployment_frame, events = _selected_events(
        independent, deployments, event, max_events=max_events
    )
    ranking_source = selected if event else independent
    ranking = _top_species(ranking_source, top_n)
    rows: list[dict[str, object]] = []
    for event_name in events:
        event_records = selected.loc[selected["sampling_event"].eq(event_name)]
        event_deployments = deployment_frame.loc[
            deployment_frame["sampling_event"].eq(event_name)
        ]
        denominator = int(event_deployments["sampling_station"].nunique())
        for item in ranking.itertuples(index=False):
            species_records = event_records.loc[
                event_records["scientific_name"].eq(item.scientific_name)
            ]
            detected = int(species_records["sampling_station"].nunique())
            occupancy = detected / denominator if denominator else np.nan
            rows.append(
                {
                    "sampling_event": event_name,
                    "scientific_name": item.scientific_name,
                    "ranking": int(item.ranking),
                    "independent_records": int(len(species_records)),
                    "detected_stations": detected,
                    "eligible_stations": denominator,
                    "occupancy": occupancy,
                    "occupancy_percent": occupancy * 100 if pd.notna(occupancy) else np.nan,
                }
            )
    return pd.DataFrame(rows)


def build_diurnality_table(
    independent: pd.DataFrame,
    deployments: pd.DataFrame,
    *,
    event: str | None = None,
    top_n: int = 15,
    max_events: int | None = None,
) -> pd.DataFrame:
    """Calcula el promedio de proporciones diurnas diarias por especie."""
    selected, _deployment_frame, events = _selected_events(
        independent, deployments, event, max_events=max_events
    )
    ranking_source = selected if event else independent
    ranking = _top_species(ranking_source, top_n)
    rows: list[dict[str, object]] = []
    for event_name in events:
        event_records = selected.loc[selected["sampling_event"].eq(event_name)].copy()
        event_records["date"] = event_records["timestamp"].dt.normalize()
        event_records["is_day"] = event_records["timestamp"].dt.hour.between(6, 17)
        daily = (
            event_records.groupby(["scientific_name", "date"], observed=True)["is_day"]
            .agg(day_records="sum", daily_records="size")
            .reset_index()
        )
        if not daily.empty:
            daily["daily_diurnality"] = daily["day_records"] / daily["daily_records"]
        for item in ranking.itertuples(index=False):
            species_daily = daily.loc[daily["scientific_name"].eq(item.scientific_name)]
            total = int(species_daily["daily_records"].sum()) if not species_daily.empty else 0
            day_total = int(species_daily["day_records"].sum()) if not species_daily.empty else 0
            value = (
                float(species_daily["daily_diurnality"].mean())
                if not species_daily.empty
                else np.nan
            )
            rows.append(
                {
                    "sampling_event": event_name,
                    "scientific_name": item.scientific_name,
                    "ranking": int(item.ranking),
                    "independent_records": total,
                    "diurnal_records": day_total,
                    "days_with_detections": int(len(species_daily)),
                    "diurnality": value,
                    "diurnality_percent": value * 100 if pd.notna(value) else np.nan,
                }
            )
    return pd.DataFrame(rows)


def build_relative_abundance_table(
    independent: pd.DataFrame,
    deployments: pd.DataFrame,
    *,
    event: str | None = None,
    top_n: int = 15,
    max_events: int | None = 5,
    multiplier: float = 100.0,
) -> pd.DataFrame:
    """Calcula el RAI como registros independientes por 100 trampas/noche."""
    selected, deployment_frame, events = _selected_events(
        independent,
        deployments,
        event,
        max_events=None if event else max_events,
    )
    if not events:
        selected = independent.copy()
        deployment_frame = _normalized_deployments(deployments)
        events = [NO_EVENT]
    ranking = _top_species(selected, top_n)
    rows: list[dict[str, object]] = []
    for event_name in events:
        event_records = selected.loc[selected["sampling_event"].eq(event_name)]
        event_deployments = deployment_frame.loc[
            deployment_frame["sampling_event"].eq(event_name)
        ].copy()
        effort = int(
            (
                event_deployments["end_date"].dt.normalize()
                - event_deployments["start_date"].dt.normalize()
            )
            .dt.days
            .clip(lower=0)
            .sum()
        )
        for item in ranking.itertuples(index=False):
            records = int(
                event_records["scientific_name"].eq(item.scientific_name).sum()
            )
            rai = records / effort * multiplier if effort else np.nan
            rows.append(
                {
                    "sampling_event": (
                        "Todo el periodo" if event_name == NO_EVENT else event_name
                    ),
                    "scientific_name": item.scientific_name,
                    "ranking": int(item.ranking),
                    "independent_records": records,
                    "sampling_effort_camera_nights": effort,
                    "rai": rai,
                    "rai_multiplier": multiplier,
                }
            )
    return pd.DataFrame(rows)


def build_activity_pattern_table(
    independent: pd.DataFrame,
    *,
    event: str | None = None,
    top_n: int = 10,
) -> pd.DataFrame:
    """Cuenta eventos independientes por especie y hora, completando horas con cero."""
    selected = independent.copy()
    event_label = "Todos los eventos"
    if event:
        event_label = str(event)
        selected = selected.loc[selected["sampling_event"].eq(event_label)].copy()
    ranking = _top_species(selected, top_n)
    if ranking.empty:
        return pd.DataFrame(
            columns=[
                "sampling_event",
                "scientific_name",
                "ranking",
                "hour",
                "independent_records",
                "species_total",
            ]
        )
    selected["hour"] = selected["timestamp"].dt.hour
    counts = (
        selected.loc[selected["scientific_name"].isin(ranking["scientific_name"])]
        .groupby(["scientific_name", "hour"], observed=True)
        .size()
        .rename("independent_records")
    )
    grid = pd.MultiIndex.from_product(
        [ranking["scientific_name"], range(24)],
        names=["scientific_name", "hour"],
    ).to_frame(index=False)
    grid = grid.merge(counts.reset_index(), on=["scientific_name", "hour"], how="left")
    grid["independent_records"] = grid["independent_records"].fillna(0).astype(int)
    grid = grid.merge(ranking, on="scientific_name", how="left")
    grid = grid.rename(columns={"independent_records_y": "species_total"})
    grid["independent_records"] = grid.pop("independent_records_x")
    grid.insert(0, "sampling_event", event_label)
    return grid.sort_values(["ranking", "hour"]).reset_index(drop=True)
