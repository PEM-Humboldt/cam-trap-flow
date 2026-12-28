# Copyright (c) 2025-2026 Instituto de Investigación de Recursos Biológicos Alexander von Humboldt (Red OTUS).
# SPDX-License-Identifier: GPL-3.0-or-later

"""Lectura y normalización de tablas exportadas por Wildlife Insights."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path
from typing import Dict, Tuple, Optional

import pandas as pd


NULL_TEXT_VALUES = {"", "nan", "none", "null", "<na>"}


def _clean_text_series(series: pd.Series) -> pd.Series:
    """Normaliza texto sin convertir valores ausentes en cadenas literales."""
    cleaned = series.astype("string").str.strip()
    return cleaned.mask(cleaned.str.casefold().isin(NULL_TEXT_VALUES))


def parse_wi_datetime(series: pd.Series) -> pd.Series:
    """Interpreta fechas ISO y regionales; ante ambigüedad utiliza día/mes/año."""
    if pd.api.types.is_datetime64_any_dtype(series):
        return pd.to_datetime(series, errors="coerce")

    cleaned = _clean_text_series(series)
    result = pd.Series(pd.NaT, index=series.index, dtype="datetime64[ns]")

    def parse_subset(values: pd.Series, *, dayfirst: bool = False) -> pd.Series:
        parsed = pd.to_datetime(
            values, format="mixed", errors="coerce", dayfirst=dayfirst
        )
        # Las gráficas requieren fechas dentro del rango nanosegundo de pandas.
        valid_year = parsed.dt.year.between(1678, 2261)
        return parsed.where(valid_year).astype("datetime64[ns]")

    slash_parts = cleaned.str.extract(
        r"^\s*(?P<first>\d{1,2})/(?P<second>\d{1,2})/(?P<year>\d{4})(?:\s|$)"
    )
    slash_mask = slash_parts["year"].notna()

    if (~slash_mask).any():
        result.loc[~slash_mask] = parse_subset(cleaned.loc[~slash_mask])
    if slash_mask.any():
        first = pd.to_numeric(slash_parts.loc[slash_mask, "first"], errors="coerce")
        second = pd.to_numeric(slash_parts.loc[slash_mask, "second"], errors="coerce")
        day_evidence = int(first.gt(12).sum())
        month_evidence = int(second.gt(12).sum())
        day_first = day_evidence >= month_evidence
        result.loc[slash_mask] = parse_subset(
            cleaned.loc[slash_mask], dayfirst=day_first
        )
    return result


def leer_csv_desde_zip(zf: zipfile.ZipFile, member: str) -> pd.DataFrame:
    """Lee un CSV del ZIP probando codificaciones y separadores compatibles."""
    with zf.open(member) as f:
        data = f.read()

    for enc in ("utf-8", "latin-1"):
        for sep in (",", ";"):
            try:
                return pd.read_csv(
                    io.BytesIO(data),
                    encoding=enc,
                    sep=sep,
                    dtype=str,
                    low_memory=False,
                )
            except Exception:
                continue

    raise ValueError(f"No fue posible leer el CSV: {member}. "
                    "Verificar formato, encoding o integridad del archivo.")


def detectar_df_images(dfs_por_nombre: Dict[str, pd.DataFrame]) -> Tuple[Optional[str], Optional[pd.DataFrame]]:
    """Identifica la tabla de imágenes por sus columnas obligatorias."""
    for nombre, df in dfs_por_nombre.items():
        if not isinstance(df, pd.DataFrame):
            continue
        cols = set(map(str, df.columns))
        base_ok = {"timestamp", "deployment_id"}.issubset(cols)
        tiene_nombre = (
            "scientific_name" in cols
            or {"genus", "species"}.issubset(cols)
            or "common_name" in cols
            or "wi_taxon_id" in cols
        )
        if base_ok and tiene_nombre:
            return nombre, df
    return None, None


def detectar_df_deployments(dfs_por_nombre: Dict[str, pd.DataFrame]) -> Tuple[Optional[str], Optional[pd.DataFrame]]:
    """Identifica la tabla de deployments por sus columnas obligatorias."""
    for nombre, df in dfs_por_nombre.items():
        if isinstance(df, pd.DataFrame):
            cols = set(map(str, df.columns))
            if {"deployment_id", "start_date", "end_date"}.issubset(cols):
                return nombre, df
    
    return None, None


def normalizar_images(df_images: pd.DataFrame) -> pd.DataFrame:
    """Normaliza fechas, identificadores y nombres taxonómicos de imágenes."""
    df = df_images.copy()

    if "timestamp" in df.columns:
        raw_timestamps = _clean_text_series(df["timestamp"])
        df["timestamp"] = parse_wi_datetime(raw_timestamps)

    if "deployment_id" in df.columns:
        df["deployment_id"] = _clean_text_series(df["deployment_id"])

    if "scientific_name" in df.columns:
        df["scientific_name"] = _clean_text_series(df["scientific_name"])
    else:
        df["scientific_name"] = None

    if "genus" in df.columns and "species" in df.columns:
        g = _clean_text_series(df["genus"])
        s = _clean_text_series(df["species"])
        combinado = g.str.cat(s, sep=" ", na_rep="").str.strip()
        combinado = combinado.mask(combinado.eq(""))
        df["scientific_name"] = df["scientific_name"].fillna(combinado)

    if "species" in df.columns:
        s_only = _clean_text_series(df["species"])
        df["scientific_name"] = df["scientific_name"].fillna(s_only)

    # Algunas exportaciones antiguas solo incluyen el nombre común.
    if "common_name" in df.columns:
        c = _clean_text_series(df["common_name"])
        df["scientific_name"] = df["scientific_name"].fillna(c)

    if "wi_taxon_id" in df.columns:
        t = _clean_text_series(df["wi_taxon_id"])
        df["scientific_name"] = df["scientific_name"].fillna(t)

    # Limpieza final: conservar como ausente lo que no se pudo identificar.
    df["scientific_name"] = _clean_text_series(df["scientific_name"])
    
    return df
