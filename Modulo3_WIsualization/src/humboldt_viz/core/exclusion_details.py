# Copyright (c) 2025-2026 Instituto de Investigación de Recursos Biológicos Alexander von Humboldt (Red OTUS).
# SPDX-License-Identifier: GPL-3.0-or-later

"""Relaciona las exclusiones con los valores del CSV de Wildlife Insights."""

import pandas as pd


LOCATION_COLUMNS = ("Archivo fuente WI", "Fila del CSV", "Motivo")
SOURCE_FIELDS = (
    "project_id", "deployment_id", "image_id", "filename", "timestamp",
    "genus", "species", "is_blank", "placename", "start_date", "end_date",
    "subproject_name",
)
DETAIL_COLUMNS = (*LOCATION_COLUMNS, *SOURCE_FIELDS)
IMAGE_EVIDENCE = {
    "TIMESTAMP_INVALID": ("timestamp",),
    "TAXON_INVALID": ("genus", "species", "is_blank"),
    "DEPLOYMENT_ID_MISSING": ("deployment_id",),
    "IMAGE_DUPLICATE": ("image_id", "genus", "species"),
    "DEPLOYMENT_NOT_FOUND": ("deployment_id", "project_id"),
    "DEPLOYMENT_PERIOD_INVALID": ("deployment_id",),
    "TIMESTAMP_OUTSIDE_DEPLOYMENT": ("timestamp", "deployment_id"),
}
EVENT_EVIDENCE = {
    "DEPLOYMENT_ID_MISSING": ("deployment_id",),
    "DEPLOYMENT_DATE_INVALID": ("start_date", "end_date"),
    "DEPLOYMENT_PERIOD_REVERSED": ("start_date", "end_date"),
    "DEPLOYMENT_DUPLICATE": ("deployment_id", "start_date", "end_date", "subproject_name"),
}


def exclusion_details(excluded: pd.DataFrame | None, source: pd.DataFrame | None) -> pd.DataFrame:
    """Conserva una fila por exclusión y recupera los campos previos a la normalización."""
    columns = (*DETAIL_COLUMNS, "_quality_code")
    if excluded is None or excluded.empty:
        return pd.DataFrame(columns=columns)

    original = excluded if source is None else source.reindex(excluded.index)
    details = original.reindex(columns=SOURCE_FIELDS).copy()
    details["Archivo fuente WI"] = excluded.get("_source_file", "No disponible")
    details["Fila del CSV"] = excluded.get("_source_row", pd.Series(pd.NA, index=excluded.index)).astype("Int64")
    details["Motivo"] = excluded["_quality_reason"]
    details["_quality_code"] = excluded["_quality_code"]
    return details.loc[:, list(columns)].sort_values(["Archivo fuente WI", "Fila del CSV"])


def _operating_periods(example: pd.Series, included_deployments: pd.DataFrame) -> str:
    matches = included_deployments.loc[
        included_deployments["project_id"].eq(str(example["project_id"]).strip())
        & included_deployments["deployment_id"].eq(str(example["deployment_id"]).strip()),
        ["start_date", "end_date"],
    ]
    days = matches.assign(
        start_date=matches["start_date"].dt.normalize(),
        end_date=matches["end_date"].dt.normalize(),
    ).drop_duplicates().sort_values(["start_date", "end_date"])
    return "; ".join(
        f"{start:%d/%m/%Y} a {end:%d/%m/%Y}"
        for start, end in days.itertuples(index=False, name=None)
    )


def summarize_exclusions(
    details: pd.DataFrame,
    evidence_fields: dict,
    *,
    included_deployments: pd.DataFrame | None = None,
) -> list[tuple]:
    """Toma un ejemplo real por archivo y motivo y conserva el conteo del grupo."""
    rows = []
    grouped = details.groupby(["Archivo fuente WI", "_quality_code", "Motivo"], dropna=False)
    for (source_file, code, reason), group in grouped:
        traceable = group.loc[group["Fila del CSV"].notna()]
        example = (traceable if not traceable.empty else group).sample(n=1).iloc[0]
        fields = evidence_fields.get(code, ())
        evidence = []
        for field in fields:
            value = example[field]
            value = str(value).strip() if pd.notna(value) else ""
            evidence.append(f"{field}: «{value}»" if value else f"{field}: sin valor")
        description = f"{reason}\nEjemplo · {' · '.join(evidence)}" if evidence else reason
        if code == "TIMESTAMP_OUTSIDE_DEPLOYMENT" and included_deployments is not None:
            periods = _operating_periods(example, included_deployments)
            if periods:
                description += f"\nFechas de operación: {periods}."
        row_number = example["Fila del CSV"]
        rows.append(
            (
                source_file,
                str(row_number) if pd.notna(row_number) else "No disponible",
                description,
                len(group),
            )
        )
    return rows
