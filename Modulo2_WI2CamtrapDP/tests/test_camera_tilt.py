# Copyright (c) 2025-2026 Instituto de Investigación de Recursos Biológicos Alexander von Humboldt (Red OTUS).
# SPDX-License-Identifier: GPL-3.0-or-later

"""Pruebas de conversión y diagnóstico de la inclinación."""

import sys
import unittest
from pathlib import Path

import pandas as pd

MODULE_ROOT = Path(__file__).resolve().parents[1]
if str(MODULE_ROOT) not in sys.path:
    sys.path.insert(0, str(MODULE_ROOT))

from camtrapdp.processor import _normalize_camera_tilts  # noqa: E402


class CameraTiltTests(unittest.TestCase):
    def test_optional_inclination_preserves_deployments_and_csv_integer_format(self):
        deployments = pd.DataFrame({
            "deployment_id": [f"DEP-{i}" for i in range(1, 11)],
            "sensor_orientation": [
                " Parallel ", "Pointed Downward", "-90", "90.0", "Other",
                "7.5", "91", "Infinity", "", None,
            ],
        })
        deployments.attrs["source_name"] = "deployments.csv"
        logs = []

        angles = _normalize_camera_tilts(deployments, logs.append)

        expected = pd.Series([0, -10, -90, 90, *([pd.NA] * 6)], dtype="Int64")
        pd.testing.assert_series_equal(angles, expected)
        output = deployments[["deployment_id"]].assign(cameraTilt=angles)
        self.assertEqual(
            output.to_csv(index=False).splitlines()[1:6],
            ["DEP-1,0", "DEP-2,-10", "DEP-3,-90", "DEP-4,90", "DEP-5,"],
        )
        self.assertEqual(len(logs), 4)
        for row, deployment_id, raw in zip(
            range(6, 10), range(5, 9), ("Other", "7.5", "91", "Infinity")
        ):
            self.assertIn(
                f"[WARN] Archivo 'deployments.csv' · fila CSV {row} · "
                f"despliegue 'DEP-{deployment_id}': sensor_orientation={raw!r}",
                logs[row - 6],
            )
