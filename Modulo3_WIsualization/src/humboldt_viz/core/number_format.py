# Copyright (c) 2025-2026 Instituto de Investigación de Recursos Biológicos Alexander von Humboldt (Red OTUS).
# SPDX-License-Identifier: GPL-3.0-or-later

"""Formato numérico común de WIsualization (convención es-CO).

Todas las cifras que ve el usuario usan punto como separador de miles y coma como
separador decimal, por ejemplo 3.132 registros, 41,91 o 98,7 %. Centralizar el
formato aquí evita que cada gráfica lo resuelva de una manera distinta.
"""

from __future__ import annotations

import math


def format_number(value: float | int, decimals: int = 0) -> str:
    """Devuelve el número con miles separados por punto y decimales con coma."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value)
    if not math.isfinite(number):
        return "N/D"
    text = f"{number:,.{decimals}f}"
    return text.replace(",", "X").replace(".", ",").replace("X", ".")


def format_percent(value: float | int, decimals: int = 0) -> str:
    """Devuelve un porcentaje con espacio antes del símbolo, por ejemplo 98,7 %."""
    text = format_number(value, decimals)
    return text if text == "N/D" else f"{text} %"
