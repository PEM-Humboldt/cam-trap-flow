# Copyright (c) 2025-2026 Instituto de Investigación de Recursos Biológicos Alexander von Humboldt (Red OTUS).
# SPDX-License-Identifier: GPL-3.0-or-later

"""Cobertura muestral a partir de incidencias por evento y día operativo."""

from dataclasses import dataclass

import pandas as pd


@dataclass(frozen=True)
class SampleCoverage:
    """Reúne las entradas del estimador y el porcentaje cuando es calculable."""
    units: int = 0
    incidences: int = 0
    uniques: int = 0
    duplicates: int = 0
    percent: float | None = None


def estimate_sample_coverage(images: pd.DataFrame, deployments: pd.DataFrame) -> SampleCoverage:
    """Aplica la cobertura de Chao y Jost en su extensión para incidencias."""
    keys = ["deployment_id"]
    if "project_id" in images and "project_id" in deployments:
        keys.insert(0, "project_id")
    if not {*keys, "timestamp", "scientific_name"} <= set(images):
        return SampleCoverage()
    if not {*keys, "start_date", "end_date"} <= set(deployments):
        return SampleCoverage()

    periods = deployments[[*keys, "start_date", "end_date"]].dropna().copy()
    for key in keys:
        periods[key] = periods[key].astype(str)
    for column in ("start_date", "end_date"):
        periods[column] = pd.to_datetime(periods[column], errors="coerce").dt.normalize()
    periods = periods.loc[periods["start_date"].le(periods["end_date"])]
    periods = periods.sort_values([*keys, "start_date"])

    # Los intervalos superpuestos de un mismo evento comparten unidades de esfuerzo.
    latest_end = periods.groupby(keys)["end_date"].cummax()
    previous_end = latest_end.groupby([periods[key] for key in keys]).shift()
    starts_interval = periods["start_date"].gt(previous_end) | previous_end.isna()
    periods = periods.groupby([*keys, starts_interval.cumsum().rename("interval")], as_index=False).agg(
        start_date=("start_date", "min"), end_date=("end_date", "max")
    )
    units = int(((periods["end_date"] - periods["start_date"]).dt.days + 1).sum())
    if not units:
        return SampleCoverage()

    incidence = images[[*keys, "timestamp", "scientific_name"]].copy()
    incidence["date"] = pd.to_datetime(incidence.pop("timestamp"), errors="coerce").dt.normalize()
    incidence = incidence.dropna(subset=["date", "scientific_name"])
    incidence = incidence.loc[incidence["scientific_name"].astype(str).str.strip().ne("")]
    incidence = incidence.drop_duplicates([*keys, "date", "scientific_name"])
    if incidence.empty or incidence[keys].isna().any().any():
        return SampleCoverage(units=units)

    for key in keys:
        incidence[key] = incidence[key].astype(str)
    matched = pd.merge_asof(
        incidence.assign(date=incidence["date"].astype("datetime64[ns]")).sort_values("date"),
        periods.assign(start_date=periods["start_date"].astype("datetime64[ns]")).sort_values("start_date"),
        left_on="date", right_on="start_date", by=keys,
    )
    if not matched["date"].le(matched["end_date"]).all():
        return SampleCoverage(units=units)

    frequencies = incidence.groupby("scientific_name").size()
    incidences = int(frequencies.sum())
    uniques = int(frequencies.eq(1).sum())
    duplicates = int(frequencies.eq(2).sum())
    if units < 2 or incidences < 2:
        return SampleCoverage(units, incidences, uniques, duplicates)
    if not uniques:
        return SampleCoverage(units, incidences, uniques, duplicates, 100.0)

    # Corrección de Chao2 cuando no hay especies detectadas en exactamente dos unidades.
    numerator = (units - 1) * (uniques if duplicates else uniques - 1)
    correction = numerator / (numerator + 2 * (duplicates or 1))
    percent = 100 * (1 - uniques / incidences * correction)
    return SampleCoverage(units, incidences, uniques, duplicates, percent)
