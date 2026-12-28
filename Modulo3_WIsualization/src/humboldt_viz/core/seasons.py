# Copyright (c) 2025-2026 Instituto de Investigación de Recursos Biológicos Alexander von Humboldt (Red OTUS).
# SPDX-License-Identifier: GPL-3.0-or-later

"""Temporadas de análisis en memoria para los proyectos de Wildlife Insights."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date

import pandas as pd

from .ecological_metrics import NO_EVENT


MAX_SEASONS = 5
SEASON_METRICS = {"occupancy", "diurnality", "relative_abundance"}


@dataclass(frozen=True)
class Season:
    """Define un rango inclusivo y su temporada de origen, si corresponde."""
    name: str
    start: date
    end: date
    source_name: str | None = None


def project_bounds(deployments: pd.DataFrame) -> tuple[date, date] | None:
    """Incluye toda la operación aprobada, también los días sin capturas."""
    if deployments.empty:
        return None
    return deployments["start_date"].min().date(), deployments["end_date"].max().date()


def ordered_seasons(seasons: Iterable[Season]) -> tuple[Season, ...]:
    """Ordena las temporadas por inicio, fin y nombre para una presentación estable."""
    return tuple(sorted(seasons, key=lambda season: (season.start, season.end, season.name.casefold())))


def original_seasons(deployments: pd.DataFrame) -> tuple[Season, ...]:
    """Recupera las temporadas nombradas en Wildlife Insights y sus límites operativos."""
    if "subproject_name" not in deployments:
        return ()
    names = deployments["subproject_name"].astype("string").str.strip()
    dates = deployments.loc[:, ["start_date", "end_date"]]
    named = dates.loc[names.notna() & ~names.str.casefold().isin(("", NO_EVENT.casefold()))]
    periods = named.groupby(names).agg(start=("start_date", "min"), end=("end_date", "max"))
    return ordered_seasons(
        Season(name, row.start.date(), row.end.date(), name)
        for name, row in periods.iterrows()
    )


def seasonal_deployments(deployments: pd.DataFrame, seasons: tuple[Season, ...]) -> pd.DataFrame:
    """Recorta cada evento a sus días de operación dentro de las temporadas elegidas."""
    windows = []
    start_days = deployments["start_date"].dt.normalize()
    end_days = deployments["end_date"].dt.normalize()
    for season in seasons:
        start, end = pd.Timestamp(season.start), pd.Timestamp(season.end)
        active = start_days.le(end) & end_days.ge(start)
        if season.source_name is not None:
            active &= deployments["subproject_name"].astype("string").str.strip().eq(season.source_name)
        window = deployments.loc[active].copy()
        if window.empty:
            continue
        window["start_date"] = start_days.loc[active].clip(lower=start)
        window["end_date"] = end_days.loc[active].clip(upper=end)
        window["subproject_name"] = season.name
        windows.append(window)
    if not windows:
        return deployments.iloc[:0].assign(subproject_name="")
    return pd.concat(windows, ignore_index=True)


def validate_season(
    candidate: Season,
    seasons: list[Season],
    index: int | None,
    deployments: pd.DataFrame,
    bounds: tuple[date, date],
) -> None:
    """Comprueba nombre, fechas y operación antes de guardar una temporada."""
    if not candidate.name or candidate.name.casefold() == NO_EVENT.casefold():
        raise ValueError("Escriba un nombre para identificar la temporada.")
    if not bounds[0] <= candidate.start <= candidate.end <= bounds[1]:
        raise ValueError("El inicio debe ser anterior o igual al fin y estar dentro del periodo operativo del proyecto.")
    others = [season for position, season in enumerate(seasons) if position != index]
    if any(season.name.casefold() == candidate.name.casefold() for season in others):
        raise ValueError("Ya existe una temporada con ese nombre.")
    if index is None and len(seasons) >= MAX_SEASONS:
        raise ValueError("Puede definir hasta cinco temporadas. Quite una para agregar otra.")
    original = seasons[index] if index is not None else None
    unchanged_dates = original is not None and (candidate.start, candidate.end) == (original.start, original.end)
    conflicts = ordered_seasons(
        season for season in others if candidate.start <= season.end and season.start <= candidate.end
    )
    if not unchanged_dates and conflicts:
        heading = "El rango elegido coincide con esta temporada." if len(conflicts) == 1 else (
            "El rango elegido coincide con estas temporadas."
        )
        ranges = "\n".join(
            f"• «{season.name}» ({season.start:%d/%m/%Y} al {season.end:%d/%m/%Y})"
            for season in conflicts
        )
        raise ValueError(f"{heading}\n{ranges}\nAjuste las fechas para que los rangos no compartan días.")
    if seasonal_deployments(deployments, (candidate,)).empty:
        raise ValueError("El rango debe incluir al menos un día de operación de un evento de muestreo de la temporada.")
