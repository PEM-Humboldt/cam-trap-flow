# Copyright (c) 2025-2026 Instituto de Investigación de Recursos Biológicos Alexander von Humboldt (Red OTUS).
# SPDX-License-Identifier: GPL-3.0-or-later

"""Formato común para los archivos CSV de WIsualization."""

from pathlib import Path

import pandas as pd


CSV_EXPORT_FILTER = "CSV UTF-8 compatible con Excel (*.csv)"

# Los valores calculados (RAI, porcentajes, tasas) se redondean a 4 decimales para que
# el CSV sea legible en Excel sin perder precisión útil. Las coordenadas geográficas,
# si llegan a exportarse, conservan todos sus decimales.
CSV_FLOAT_DECIMALS = 4
_COORDINATE_HINTS = ("lat", "lon", "coord")


def _round_calculated_values(data: pd.DataFrame) -> pd.DataFrame:
    """Redondea las columnas decimales calculadas, sin modificar la tabla original."""
    float_columns = [
        column for column in data.select_dtypes(include="float").columns
        if not any(hint in str(column).lower() for hint in _COORDINATE_HINTS)
    ]
    if not float_columns:
        return data
    rounded = data.copy()
    rounded[float_columns] = rounded[float_columns].round(CSV_FLOAT_DECIMALS)
    return rounded


def write_csv_export(data: pd.DataFrame, filename: str | Path) -> None:
    """Guarda una tabla con las convenciones de exportación del módulo."""
    _round_calculated_values(data).to_csv(
        filename,
        index=False,
        sep=";",
        decimal=",",
        encoding="utf-8-sig",
        lineterminator="\n",
        date_format="%Y-%m-%d %H:%M:%S",
    )
