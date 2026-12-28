# Copyright (c) 2025-2026 Instituto de Investigación de Recursos Biológicos Alexander von Humboldt (Red OTUS).
# SPDX-License-Identifier: GPL-3.0-or-later

"""Verifica la convención numérica es-CO y el redondeo de los CSV exportados."""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

MODULE_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(MODULE_ROOT / "src"))

import pandas as pd  # noqa: E402

from humboldt_viz.core.csv_export import write_csv_export  # noqa: E402
from humboldt_viz.core.number_format import format_number, format_percent  # noqa: E402


def verify() -> None:
    assert format_number(3132) == "3.132"
    assert format_number(41.911764705882355, 2) == "41,91"
    assert format_number(1234567.891, 1) == "1.234.567,9"
    assert format_number(0.84, 3) == "0,840"
    assert format_number(float("nan")) == "N/D"
    assert format_percent(98.66, 1) == "98,7 %"
    assert format_percent(100) == "100 %"

    data = pd.DataFrame({"rai": [41.911764705882355], "latitude": [6.123456789]})
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "rai.csv"
        write_csv_export(data, path)
        content = path.read_text(encoding="utf-8-sig").splitlines()
    assert content[1] == "41,9118;6,123456789", content
    print("Verificación de formato numérico: separadores es-CO y redondeo de CSV.")


if __name__ == "__main__":
    verify()
