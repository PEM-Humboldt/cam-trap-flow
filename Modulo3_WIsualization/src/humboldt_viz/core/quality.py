# Copyright (c) 2025-2026 Instituto de Investigación de Recursos Biológicos Alexander von Humboldt (Red OTUS).
# SPDX-License-Identifier: GPL-3.0-or-later

"""Evaluación trazable de calidad para las visualizaciones de WIsualization."""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from .io_detect import parse_wi_datetime


INVALID_TAXON_VALUES = {
    "",
    "<na>",
    "blank",
    "nan",
    "no cv result",
    "none",
    "null",
    "unknown",
}


@dataclass(frozen=True)
class QualityIssueCount:
    """Conteo y explicación breve de una regla de calidad."""

    code: str
    label: str
    count: int


@dataclass(frozen=True)
class DataQualityReport:
    """Resume los registros y eventos de muestreo evaluados."""

    total_records: int
    included_records: int
    excluded_records: int
    image_issues: tuple[QualityIssueCount, ...]
    total_deployments: int
    included_deployments: int
    excluded_deployments: int
    deployment_issues: tuple[QualityIssueCount, ...]

    def image_issue_count(self, code: str) -> int:
        return next((issue.count for issue in self.image_issues if issue.code == code), 0)


@dataclass
class DataQualityResult:
    """Datos admitidos, cuarentena y reporte resultante de una evaluación."""

    included_images: pd.DataFrame
    excluded_images: pd.DataFrame
    included_deployments: pd.DataFrame
    excluded_deployments: pd.DataFrame
    report: DataQualityReport


IMAGE_RULE_LABELS = {
    "TIMESTAMP_INVALID": "Falta la fecha de captura o no se puede leer.",
    "TAXON_INVALID": "Falta una identificación de especie o la imagen está marcada como vacía.",
    "DEPLOYMENT_ID_MISSING": "El registro no indica a qué evento de muestreo pertenece.",
    "IMAGE_DUPLICATE": "La misma imagen ya aparece con la misma especie.",
    "DEPLOYMENT_NOT_FOUND": "El evento indicado no aparece en el archivo de eventos de este proyecto.",
    "DEPLOYMENT_PERIOD_INVALID": "El evento indicado no tiene un periodo de operación utilizable.",
    "TIMESTAMP_OUTSIDE_DEPLOYMENT": "La fecha de captura está fuera de las fechas de operación del evento.",
}

DEPLOYMENT_RULE_LABELS = {
    "DEPLOYMENT_ID_MISSING": "Falta el identificador del evento de muestreo.",
    "DEPLOYMENT_DATE_INVALID": "Falta la fecha de inicio o de cierre, o alguna de ellas no se puede leer.",
    "DEPLOYMENT_PERIOD_REVERSED": "El cierre del evento figura antes de su inicio.",
    "DEPLOYMENT_DUPLICATE": "El evento ya aparece con el mismo inicio y cierre.",
}


def _clean_text(series: pd.Series) -> pd.Series:
    cleaned = series.astype("string").str.strip()
    return cleaned.mask(cleaned.str.casefold().isin({"", "nan", "none", "null", "<na>"}))


def _parse_datetime(series: pd.Series) -> pd.Series:
    return parse_wi_datetime(series)


def _assign_first_reason(
    codes: pd.Series,
    mask: pd.Series,
    code: str,
) -> pd.Series:
    """Devuelve una copia con la regla asignada solo a filas aún válidas."""
    result = codes.copy()
    eligible = mask.fillna(False) & codes.eq("")
    result.loc[eligible] = code
    return result


def _normalize_deployments(deployments: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    frame = deployments.copy()
    frame["project_id"] = _clean_text(frame["project_id"])
    frame["deployment_id"] = _clean_text(frame["deployment_id"])
    frame["start_date"] = _parse_datetime(frame["start_date"])
    frame["end_date"] = _parse_datetime(frame["end_date"])
    frame["_quality_code"] = pd.Series("", index=frame.index, dtype="string")

    frame["_quality_code"] = _assign_first_reason(
        frame["_quality_code"], frame["deployment_id"].isna(), "DEPLOYMENT_ID_MISSING"
    )
    date_invalid = frame["start_date"].isna() | frame["end_date"].isna()
    frame["_quality_code"] = _assign_first_reason(
        frame["_quality_code"], date_invalid, "DEPLOYMENT_DATE_INVALID"
    )
    period_reversed = frame["end_date"].lt(frame["start_date"])
    frame["_quality_code"] = _assign_first_reason(
        frame["_quality_code"], period_reversed, "DEPLOYMENT_PERIOD_REVERSED"
    )

    duplicate_columns = ["project_id", "deployment_id", "start_date", "end_date"]
    if "subproject_name" in frame.columns:
        duplicate_columns.append("subproject_name")
    duplicates = frame.duplicated(duplicate_columns, keep="first")
    frame["_quality_code"] = _assign_first_reason(
        frame["_quality_code"], duplicates, "DEPLOYMENT_DUPLICATE"
    )

    included = frame.loc[frame["_quality_code"].eq("")].copy()
    excluded = frame.loc[frame["_quality_code"].ne("")].copy()
    excluded["_quality_reason"] = excluded["_quality_code"].map(DEPLOYMENT_RULE_LABELS)
    return included, excluded


def _valid_taxon_mask(images: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    """Valida binomios de WI y devuelve también el nombre científico definitivo."""
    if {"genus", "species"}.issubset(images.columns):
        genus = _clean_text(images["genus"])
        species = _clean_text(images["species"])
        genus_invalid = genus.isna() | genus.str.casefold().isin(INVALID_TAXON_VALUES)
        species_invalid = species.isna() | species.str.casefold().isin(INVALID_TAXON_VALUES)
        valid = ~(genus_invalid | species_invalid)
        scientific_name = genus.str.cat(species, sep=" ")
    else:
        scientific_name = _clean_text(images["scientific_name"])
        valid = scientific_name.notna() & ~scientific_name.str.casefold().isin(
            INVALID_TAXON_VALUES
        )

    if "is_blank" in images.columns:
        blank = _clean_text(images["is_blank"]).str.casefold().isin(
            {"1", "true", "yes", "y", "sí", "si"}
        )
        valid &= ~blank.fillna(False)
    return valid, scientific_name


def _image_duplicate_mask(images: pd.DataFrame) -> pd.Series:
    if "image_id" not in images.columns:
        return pd.Series(False, index=images.index)
    image_ids = _clean_text(images["image_id"])
    scientific_names = _clean_text(images["scientific_name"])
    duplicate_keys = pd.DataFrame(
        {"image_id": image_ids, "scientific_name": scientific_names},
        index=images.index,
    )
    complete_key = duplicate_keys.notna().all(axis=1)
    return complete_key & duplicate_keys.duplicated(
        ["image_id", "scientific_name"], keep="first"
    )


def _resolve_deployment_periods(
    images: pd.DataFrame,
    deployments: pd.DataFrame,
) -> tuple[pd.Series, pd.Series, pd.Series]:
    """Clasifica correspondencia y periodo sin multiplicar las filas originales."""
    index = images.index
    not_found = pd.Series(False, index=index)
    invalid_period = pd.Series(False, index=index)
    outside_period = pd.Series(False, index=index)
    if images.empty:
        return not_found, invalid_period, outside_period

    raw_key_frame = deployments[["project_id", "deployment_id"]].copy()
    raw_key_frame["project_id"] = _clean_text(raw_key_frame["project_id"])
    raw_key_frame["deployment_id"] = _clean_text(raw_key_frame["deployment_id"])
    raw_key_frame = raw_key_frame.dropna(subset=["project_id", "deployment_id"])
    raw_keys = set(raw_key_frame.itertuples(index=False, name=None))
    valid_deployments, _ = _normalize_deployments(deployments)
    valid_key_frame = valid_deployments[["project_id", "deployment_id"]].dropna()
    valid_keys = set(valid_key_frame.itertuples(index=False, name=None))

    project_ids = _clean_text(images["project_id"])
    deployment_ids = _clean_text(images["deployment_id"])
    keys = pd.Series(list(zip(project_ids, deployment_ids)), index=index, dtype="object")
    not_found = ~keys.isin(raw_keys)
    invalid_period = keys.isin(raw_keys) & ~keys.isin(valid_keys)

    candidates = images[["project_id", "deployment_id", "timestamp"]].copy()
    candidates["_image_index"] = candidates.index
    period_columns = ["project_id", "deployment_id", "start_date", "end_date"]
    periods = valid_deployments[period_columns].copy()
    candidates = candidates.merge(
        periods,
        on=["project_id", "deployment_id"],
        how="left",
    )
    candidates["_period_match"] = candidates["timestamp"].dt.normalize().between(
        candidates["start_date"].dt.normalize(),
        candidates["end_date"].dt.normalize(),
    )
    any_match = candidates.groupby("_image_index")["_period_match"].any()
    has_valid_candidate = keys.isin(valid_keys)
    matched_by_index = pd.Series(index=index, dtype="bool")
    matched_by_index.loc[:] = index.to_series().map(any_match).fillna(False).to_numpy()
    outside_period = has_valid_candidate & ~matched_by_index
    return not_found, invalid_period, outside_period


def evaluate_data_quality(
    normalized_images: pd.DataFrame,
    deployments: pd.DataFrame,
) -> DataQualityResult:
    """Separa las filas utilizables y asigna a cada exclusión su primer motivo."""
    images = normalized_images.copy()
    images["project_id"] = _clean_text(images["project_id"])
    images["deployment_id"] = _clean_text(images["deployment_id"])
    images["timestamp"] = _parse_datetime(images["timestamp"])
    images["_quality_code"] = pd.Series("", index=images.index, dtype="string")

    valid_taxon, scientific_name = _valid_taxon_mask(images)
    images["scientific_name"] = scientific_name
    images["_quality_code"] = _assign_first_reason(
        images["_quality_code"], images["timestamp"].isna(), "TIMESTAMP_INVALID"
    )
    images["_quality_code"] = _assign_first_reason(
        images["_quality_code"], ~valid_taxon, "TAXON_INVALID"
    )
    images["_quality_code"] = _assign_first_reason(
        images["_quality_code"], images["deployment_id"].isna(), "DEPLOYMENT_ID_MISSING"
    )
    images["_quality_code"] = _assign_first_reason(
        images["_quality_code"], _image_duplicate_mask(images), "IMAGE_DUPLICATE"
    )

    candidates = images.loc[images["_quality_code"].eq("")]
    not_found, invalid_period, outside_period = _resolve_deployment_periods(
        candidates, deployments
    )
    images["_quality_code"] = _assign_first_reason(
        images["_quality_code"], not_found, "DEPLOYMENT_NOT_FOUND"
    )
    images["_quality_code"] = _assign_first_reason(
        images["_quality_code"], invalid_period, "DEPLOYMENT_PERIOD_INVALID"
    )
    images["_quality_code"] = _assign_first_reason(
        images["_quality_code"], outside_period, "TIMESTAMP_OUTSIDE_DEPLOYMENT"
    )

    included_images = images.loc[images["_quality_code"].eq("")].copy()
    excluded_images = images.loc[images["_quality_code"].ne("")].copy()
    excluded_images["_quality_reason"] = excluded_images["_quality_code"].map(
        IMAGE_RULE_LABELS
    )

    included_deployments, excluded_deployments = _normalize_deployments(deployments)
    image_counts = excluded_images["_quality_code"].value_counts()
    deployment_counts = excluded_deployments["_quality_code"].value_counts()
    image_issues = tuple(
        QualityIssueCount(code, label, int(image_counts.get(code, 0)))
        for code, label in IMAGE_RULE_LABELS.items()
        if image_counts.get(code, 0) > 0
    )
    deployment_issues = tuple(
        QualityIssueCount(code, label, int(deployment_counts.get(code, 0)))
        for code, label in DEPLOYMENT_RULE_LABELS.items()
        if deployment_counts.get(code, 0) > 0
    )
    report = DataQualityReport(
        total_records=len(images),
        included_records=len(included_images),
        excluded_records=len(excluded_images),
        image_issues=image_issues,
        total_deployments=len(deployments),
        included_deployments=len(included_deployments),
        excluded_deployments=len(excluded_deployments),
        deployment_issues=deployment_issues,
    )
    return DataQualityResult(
        included_images=included_images,
        excluded_images=excluded_images,
        included_deployments=included_deployments,
        excluded_deployments=excluded_deployments,
        report=report,
    )
